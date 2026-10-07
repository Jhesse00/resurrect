import os
from pathlib import Path

from pydantic import Field

from shared.contracts import Contract, Profile


class BridgeSettings(Contract):
    data_dir: Path
    vboxmanage: Path
    grant_public_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    keys: dict
    networks: list[str]
    devices: list[dict]
    qualification_mode: bool = False

    @classmethod
    def load(cls):
        return cls.model_validate_json(Path(os.environ["RESURRECT_BRIDGE_CONFIG"]).read_text())

    def entry(self, device_id: str):
        for entry in self.devices:
            profile = Profile.model_validate(entry["profile"])
            if str(profile.device_id) == device_id:
                return profile, entry["local"]
        raise ValueError("Device is not allowlisted")
