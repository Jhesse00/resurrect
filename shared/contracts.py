"""Wire contracts. No contract contains a command or executable path."""

import hashlib
import json
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class State(StrEnum):
    UNKNOWN = "UNKNOWN"
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNREACHABLE = "UNREACHABLE"
    OS_FAILURE = "OS_FAILURE"
    DIAGNOSING = "DIAGNOSING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    RECOVERY_BOOT = "RECOVERY_BOOT"
    RECOVERING = "RECOVERING"
    REBOOTING = "REBOOTING"
    VERIFYING = "VERIFYING"
    ESCALATED = "ESCALATED"


class Tool(StrEnum):
    SCAN = "scan"
    BOOT = "boot_recovery"
    BCD = "repair_bcd"
    SFC = "offline_system_repair"
    UPDATE = "rollback_update"
    SNAPSHOT = "restore_snapshot"
    REBOOT = "boot_windows"


class Health(Contract):
    required_services: StrictBool
    storage_writable: StrictBool
    system_integrity: StrictBool | None = None
    servicing_clear: StrictBool | None = None
    check_id: UUID | None = None
    checked_at: float | None = None
    details: dict[str, str] = Field(default_factory=dict)

    def passes(self) -> bool:
        return all(
            x is True
            for x in (
                self.required_services,
                self.storage_writable,
                self.system_integrity,
                self.servicing_clear,
            )
        )


class Heartbeat(Contract):
    device_id: UUID
    boot_id: str = Field(min_length=8, max_length=128)
    sequence: int = Field(ge=0)
    uptime_seconds: float = Field(ge=0)
    agent_version: str = Field(max_length=40)
    health: Health


class DiskIdentity(Contract):
    disk_guid: UUID
    windows_partition_guid: UUID
    efi_partition_guid: UUID


class Profile(Contract):
    device_id: UUID
    vm_id: UUID
    name: str = Field(min_length=1, max_length=100)
    disk: DiskIdentity
    windows_build: str = Field(pattern=r"^\d+\.\d+\.\d+\.\d+$")
    qualified_update_builds: list[str] = Field(default_factory=list)
    edition: str
    language: str
    baseline_snapshot: UUID
    baseline_boot_id: str = Field(min_length=8, max_length=128)
    recovery_media_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    repair_media_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    qualified: bool = False


class Finding(Contract):
    id: UUID
    category: Literal["bcd", "system_files", "updates", "disk", "identity", "event_logs"]
    observed: dict
    collector: str
    collected_at: float
    artifact_hashes: dict[str, str] = Field(default_factory=dict)


class Scan(Contract):
    device_id: UUID
    session_id: UUID
    findings: list[Finding]
    compatible: bool
    errors: list[str] = Field(default_factory=list)


class Diagnosis(Contract):
    model_config = ConfigDict(extra="forbid", strict=True)
    diagnosis: Literal[
        "boot_configuration_corruption",
        "system_file_corruption",
        "update_failure",
        "unknown",
    ]
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[UUID] = Field(min_length=1)
    playbook: Literal["repair_bcd", "offline_system_repair", "rollback_update", "restore_snapshot"]
    explanation: str = Field(min_length=1, max_length=2000)


class Parameters(Contract):
    update_mode: Literal["revert_pending", "remove_package"] | None = None
    package_identity: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.~\-]{1,240}$")
    snapshot_id: UUID | None = None

    @model_validator(mode="after")
    def package_consistency(self):
        if self.update_mode == "remove_package" and not self.package_identity:
            raise ValueError("remove_package needs a qualified package identity")
        return self


class Plan(Contract):
    device_id: UUID
    incident_id: UUID
    tool: Tool
    parameters: Parameters = Field(default_factory=Parameters)
    evidence_revision: int = Field(ge=0)
    session_id: UUID
    explanation: str = Field(max_length=2000)

    def digest(self) -> str:
        data = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(data.encode()).hexdigest()


class ExecutionGrant(Contract):
    plan: Plan
    approval_id: UUID
    expires_at: float
    approved_by: str
    signature: str = Field(pattern=r"^[0-9a-f]{128}$")


class Job(Contract):
    operation_id: UUID
    device_id: UUID
    session_id: UUID
    tool: Tool
    parameters: Parameters = Field(default_factory=Parameters)
    grant: ExecutionGrant | None = None


class JobResult(Contract):
    operation_id: UUID
    session_id: UUID
    status: Literal["succeeded", "failed", "uncertain"]
    output: dict = Field(default_factory=dict)
    error: str | None = Field(default=None, max_length=4000)


class RecoveryHello(Contract):
    device_id: UUID
    session_id: UUID
    agent_version: str


class Decision(Contract):
    approve: bool
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class Login(Contract):
    username: str = Field(max_length=80)
    password: str = Field(max_length=256)


class ArtifactChunk(Contract):
    content: str = Field(max_length=65536)


class ArtifactCommit(Contract):
    chunks: int = Field(ge=1, le=342)
