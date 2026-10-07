"""pywin32 service wrapper. Install with the same account that owns VBox registration."""

import os
import subprocess
from pathlib import Path

import servicemanager
import win32event
import win32service
import win32serviceutil


class BridgeService(win32serviceutil.ServiceFramework):
    _svc_name_ = "ResurrectBridge"
    _svc_display_name_ = "Resurrect Recovery Bridge"

    def __init__(self, args):
        super().__init__(args)
        self.stop_event = win32event.CreateEvent(None, 0, 0, None)
        self.process = None

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        if self.process:
            self.process.terminate()
        win32event.SetEvent(self.stop_event)

    def SvcDoRun(self):
        root = Path(__file__).resolve().parents[2]
        config_path = Path(
            os.environ.get("RESURRECT_SERVICE_CONFIG", "C:/ProgramData/Resurrect/service.json")
        )
        import json

        config = json.loads(config_path.read_text(encoding="utf-8-sig"))
        environment = os.environ.copy()
        environment["RESURRECT_BRIDGE_CONFIG"] = config["bridge_config"]
        command = [
            config["python"],
            "-m",
            "scripts.serve",
            "bridge",
            "--cert",
            config["cert"],
            "--key",
            config["key"],
            "--host",
            config["host"],
            "--port",
            str(config["port"]),
        ]
        if config.get("client_ca"):
            command += ["--client-ca", config["client_ca"]]
        log_path = Path(config["log_path"])
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("ab") as log:
            self.process = subprocess.Popen(
                command,
                cwd=root,
                env=environment,
                stdout=log,
                stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            while win32event.WaitForSingleObject(self.stop_event, 1000) == win32event.WAIT_TIMEOUT:
                if self.process.poll() is not None:
                    servicemanager.LogErrorMsg(
                        f"Resurrect bridge exited: {self.process.returncode}"
                    )
                    raise RuntimeError("Bridge process exited")
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.process.kill()


if __name__ == "__main__":
    win32serviceutil.HandleCommandLine(BridgeService)
