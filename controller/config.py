import os
from pathlib import Path
from typing import Literal

from pydantic import Field

from shared.contracts import Contract


class Settings(Contract):
    data_dir: Path
    bridge_url: str
    bridge_key_id: str
    bridge_secret: str = Field(min_length=32)
    grant_secret: str = Field(min_length=32)
    session_secret: str = Field(min_length=32)
    ca_file: str
    client_cert: str | None = None
    client_key: str | None = None
    keys: dict
    users: dict
    networks: list[str]
    origin: str
    dashboard_dir: Path | None = None
    heartbeat_interval: int = 10
    unreachable_after: int = 90
    recovery_boot_timeout: int = 300
    windows_boot_timeout: int = 600
    approval_seconds: int = 900
    model_base_url: str | None = None
    model_name: str | None = None
    model_response_format: Literal['json_schema', 'json_object'] = 'json_schema'
    model_key_env: str = "RESURRECT_MODEL_API_KEY"
    qualification_mode: bool = False

    @classmethod
    def load(cls):
        return cls.model_validate_json(Path(os.environ["RESURRECT_CONTROLLER_CONFIG"]).read_text())
