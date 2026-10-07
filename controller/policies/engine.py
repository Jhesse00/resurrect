from shared.contracts import Diagnosis, Parameters, Profile, Scan, Tool


def select_parameters(diagnosis: Diagnosis, scan: Scan, profile: Profile) -> Parameters:
    if not profile.qualified or not scan.compatible:
        raise ValueError("Recovery prerequisites are not qualified")
    findings = {str(x.id): x for x in scan.findings}
    if any(str(x) not in findings for x in diagnosis.evidence_ids):
        raise ValueError("Model referenced evidence that was not collected")
    if diagnosis.diagnosis == "unknown":
        raise ValueError("Unknown diagnosis must escalate")
    cited = [findings[str(x)] for x in diagnosis.evidence_ids]
    if diagnosis.playbook == Tool.BCD.value:
        if diagnosis.diagnosis != "boot_configuration_corruption" or not any(
            x.category == "bcd" and x.observed.get("invalid") is True for x in cited
        ):
            raise ValueError("BCD repair lacks positive corruption evidence")
    elif diagnosis.playbook == Tool.SFC.value:
        if diagnosis.diagnosis != "system_file_corruption" or not any(
            x.category == "system_files" and x.observed.get("corruption") is True for x in cited
        ):
            raise ValueError("Servicing repair lacks positive corruption evidence")
    elif diagnosis.playbook == Tool.UPDATE.value:
        if diagnosis.diagnosis != "update_failure":
            raise ValueError("Update rollback requires update failure diagnosis")
        update = next(
            (
                x
                for x in cited
                if x.category == "updates" and x.observed.get("failure_evidence") is True
            ),
            None,
        )
        if not update:
            raise ValueError("Update rollback lacks failure evidence")
        if update.observed.get("pending") is True:
            return Parameters(update_mode="revert_pending")
        package = update.observed.get("qualified_removable_package")
        if not package:
            raise ValueError("No supported removable package identified")
        return Parameters(update_mode="remove_package", package_identity=package)
    elif diagnosis.playbook == Tool.SNAPSHOT.value:
        if diagnosis.diagnosis != "update_failure" or not any(
            x.category == "updates" and x.observed.get("failure_evidence") is True for x in cited
        ):
            raise ValueError("Snapshot fallback requires actual update failure evidence")
        return Parameters(snapshot_id=profile.baseline_snapshot)
    else:
        raise ValueError("Tool not allowlisted")
    return Parameters()
