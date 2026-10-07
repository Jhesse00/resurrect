import hashlib
import re
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from Registry import Registry

from recovery_agent.disk import OfflineDisk
from recovery_agent.runtime import probe
from shared.contracts import Finding, Job, Profile, Scan, Tool


class RecoveryTools:
    """Fixed tool implementations. All paths come from local config or identified partitions."""

    def __init__(self, profile: Profile, config: dict):
        self.profile, self.config = profile, config
        self.log_dir = Path(config["log_dir"])
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def run(self, operation: str, arguments: list[str], timeout=120):
        started = time.time()
        try:
            result = subprocess.run(
                arguments,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            # A killed servicing process can have partially modified the image.
            # Preserve its partial output and let the agent report uncertainty.
            def decode(value):
                return (
                    value.decode("utf-8", errors="replace")
                    if isinstance(value, bytes)
                    else value or ""
                )

            artifact = self.log_dir / f"{operation}-{uuid4()}.log"
            artifact.write_text(
                decode(exc.stdout)
                + "\n"
                + decode(exc.stderr)
                + f"\nResurrect: command timed out after {timeout} seconds; outcome uncertain.\n",
                encoding="utf-8",
            )
            raise
        text = result.stdout + "\n" + result.stderr
        artifact = self.log_dir / f"{operation}-{uuid4()}.log"
        artifact.write_text(text, encoding="utf-8")
        return {
            "exit_code": result.returncode,
            "output": text[-32000:],
            "duration_seconds": time.time() - started,
            "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        }

    def roots(self):
        disk = OfflineDisk(self.profile).inspect()
        windows = Path(disk["windows_root"]) / "Windows"
        registry = Registry.Registry(str(windows / "System32/config/SOFTWARE"))
        key = registry.open("Microsoft\\Windows NT\\CurrentVersion")
        build = f"10.0.{key.value('CurrentBuildNumber').value()}.{key.value('UBR').value()}"
        if (
            build not in [self.profile.windows_build, *self.profile.qualified_update_builds]
            or key.value("EditionID").value() != self.profile.edition
        ):
            raise ValueError("Offline Windows build/edition differs from qualified profile")
        disk["windows_build"] = build
        disk["edition"] = key.value("EditionID").value()
        return disk, windows, Path(disk["efi_root"])

    def finding(self, category, observed, results=()):
        return Finding(
            id=uuid4(),
            category=category,
            observed=observed,
            collector="resurrect-winpe/0.1.0",
            collected_at=time.time(),
            artifact_hashes={str(i): result["artifact_sha256"] for i, result in enumerate(results)},
        )

    def scan(self, job: Job):
        disk, windows, efi = self.roots()
        disk["recovery_runtime"] = probe()
        bcd = self.run(
            "inspect-bcd",
            [
                "bcdedit.exe",
                "/store",
                str(efi / "EFI/Microsoft/Boot/BCD"),
                "/enum",
                "all",
            ],
        )
        store = efi / "EFI/Microsoft/Boot/BCD"
        if not store.exists():
            bcd_invalid = True
        else:
            with store.open("rb") as stream:
                header_valid = stream.read(4) == b"regf"
            if not header_valid:
                bcd_invalid = True
            elif bcd["exit_code"] == 0:
                bcd_invalid = not all(
                    label in bcd["output"]
                    for label in ("Windows Boot Manager", "Windows Boot Loader")
                )
            else:
                bcd_invalid = None  # Access/collector errors are not corruption evidence.
        sfc = self.run(
            "verify-system-files",
            [
                "sfc.exe",
                "/verifyonly",
                f"/offbootdir={efi}",
                f"/offwindir={windows}",
                f"/offlogfile={self.log_dir / 'sfc-verify.log'}",
            ],
            timeout=1800,
        )
        packages = self.run(
            "inspect-packages",
            ["dism.exe", "/English", f"/Image:{windows.parent}", "/Get-Packages"],
        )
        filesystem = self.run(
            "inspect-filesystem", ["chkdsk.exe", windows.parent.drive], timeout=300
        )
        event_results = {}
        for channel in ("System", "Setup"):
            path = windows / f"System32/winevt/Logs/{channel}.evtx"
            if path.exists():
                event_results[channel] = self.run(
                    f"inspect-events-{channel.lower()}",
                    ["wevtutil.exe", "qe", str(path), "/lf:true", "/f:xml", "/rd:true", "/c:20"],
                    timeout=60,
                )
        text = sfc["output"].lower().replace("\x00", "")
        corruption = (
            True
            if "found integrity violations" in text
            else False
            if "did not find any integrity violations" in text
            else None
        )
        pending = bool(
            re.search(r"State\s*:\s*(Install Pending|Uninstall Pending)", packages["output"])
        )
        # Positive CBS failure evidence is separate from merely finding installed/pending packages.
        cbs_path = windows / "Logs/CBS/CBS.log"
        cbs_tail = ""
        if cbs_path.exists():
            with cbs_path.open("rb") as stream:
                stream.seek(max(0, cbs_path.stat().st_size - 256000))
                cbs_tail = stream.read().decode("utf-8", errors="replace")
        failure = bool(
            re.search(
                r"(?:Failed to|failure).*?(?:package|update|pending)",
                cbs_tail,
                re.IGNORECASE,
            )
        )
        qualified_package = self.config.get("qualified_removable_package")
        if qualified_package and qualified_package not in packages["output"]:
            qualified_package = None
        errors = []
        if corruption is None:
            errors.append("SFC verification result could not be established")
        if packages["exit_code"] != 0:
            errors.append("Offline package inventory failed")
        scan = Scan(
            device_id=job.device_id,
            session_id=job.session_id,
            compatible=True,
            errors=errors,
            findings=[
                self.finding("identity", disk),
                self.finding("disk", {"read_only_check": filesystem}, [filesystem]),
                self.finding(
                    "event_logs", {"channels": event_results}, list(event_results.values())
                ),
                self.finding("bcd", {"invalid": bcd_invalid, "result": bcd}, [bcd]),
                self.finding("system_files", {"corruption": corruption, "result": sfc}, [sfc]),
                self.finding(
                    "updates",
                    {
                        "pending": pending,
                        "failure_evidence": failure,
                        "qualified_removable_package": qualified_package,
                        "result": packages,
                        "cbs_tail": cbs_tail[-16000:],
                    },
                    [packages],
                ),
            ],
        )
        return {"scan": scan.model_dump(mode="json")}

    def repair_bcd(self, job: Job):
        _, windows, efi = self.roots()
        original = efi / "EFI/Microsoft/Boot/BCD"
        if original.exists():
            backup = original.with_name(f"BCD.resurrect-{job.operation_id}.bak")
            if backup.exists():
                raise ValueError("BCD operation backup already exists; reconcile before retrying")
            original.replace(backup)
        repaired = self.run(
            "repair-bcd",
            ["bcdboot.exe", str(windows), "/s", efi.drive, "/f", "UEFI", "/c"],
            timeout=120,
        )
        check = self.run("verify-bcd", ["bcdedit.exe", "/store", str(original), "/enum", "all"])
        if repaired["exit_code"] or check["exit_code"]:
            raise ValueError("BCD repair or its offline postcondition failed")
        return {"repair": repaired, "postcondition": check}

    def offline_system_repair(self, job: Job):
        _, windows, efi = self.roots()
        source_value = self.config["repair_wim"]
        if source_value == "OPTICAL:/ResurrectSources/repair.wim":
            sources = [
                Path(f"{letter}:/ResurrectSources/repair.wim")
                for letter in "DEFGHIJKLMNOPQRSTUVWYZ"
                if Path(f"{letter}:/ResurrectSources/repair.wim").exists()
            ]
            if len(sources) != 1:
                raise ValueError("Trusted optical repair source is not unique")
            source = sources[0]
        else:
            source = Path(source_value).resolve(strict=True)
        with source.open("rb") as stream:
            if (
                hashlib.file_digest(stream, "sha256").hexdigest()
                != self.config["repair_wim_sha256"]
            ):
                raise ValueError("Trusted WIM hash mismatch")
        index = int(self.config["repair_wim_index"])
        if index < 1:
            raise ValueError("Invalid trusted WIM index")
        repair = self.run(
            "restore-component-store",
            [
                "dism.exe",
                "/English",
                f"/Image:{windows.parent}",
                "/Cleanup-Image",
                "/RestoreHealth",
                f"/Source:WIM:{source}:{index}",
                "/LimitAccess",
                f"/ScratchDir:{self.log_dir}",
                f"/LogPath:{self.log_dir / 'dism-repair.log'}",
            ],
            timeout=1800,
        )
        if repair["exit_code"] not in (0, 3010):
            raise ValueError("Offline DISM repair failed; inspect servicing logs")
        sfc = self.run(
            "repair-system-files",
            [
                "sfc.exe",
                "/scannow",
                f"/offbootdir={efi}",
                f"/offwindir={windows}",
                f"/offlogfile={self.log_dir / 'sfc-repair.log'}",
            ],
            timeout=1800,
        )
        if sfc["exit_code"]:
            raise ValueError("Offline SFC failed")
        return {"dism": repair, "sfc": sfc}

    def rollback_update(self, job: Job):
        _, windows, _ = self.roots()
        args = ["dism.exe", "/English", f"/Image:{windows.parent}"]
        if job.parameters.update_mode == "revert_pending":
            args += ["/Cleanup-Image", "/RevertPendingActions"]
        elif (
            job.parameters.update_mode == "remove_package"
            and job.parameters.package_identity == self.config.get("qualified_removable_package")
        ):
            args += [
                "/Remove-Package",
                f"/PackageName:{job.parameters.package_identity}",
                "/NoRestart",
            ]
        else:
            raise ValueError("Unsupported rollback parameters")
        args += [
            f"/ScratchDir:{self.log_dir}",
            f"/LogPath:{self.log_dir / 'dism-rollback.log'}",
        ]
        result = self.run("rollback-update", args, timeout=1800)
        if result["exit_code"] not in (0, 3010):
            raise ValueError("Offline servicing rollback failed")
        return {"rollback": result}

    def execute(self, job: Job):
        registry = {
            Tool.SCAN: self.scan,
            Tool.BCD: self.repair_bcd,
            Tool.SFC: self.offline_system_repair,
            Tool.UPDATE: self.rollback_update,
        }
        if job.tool not in registry:
            raise ValueError("Tool is not available inside WinPE")
        return registry[job.tool](job)
