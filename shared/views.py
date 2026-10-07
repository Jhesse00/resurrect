"""Dashboard response contracts; internal dispatch credentials are not exposed."""

from uuid import UUID

from shared.contracts import Contract, Health, Heartbeat, Plan, Profile, State


class DeviceView(Contract):
    id: UUID
    profile: Profile
    state: State
    registered_at: float
    last_seen: float | None
    boot_id: str | None
    sequence: int
    health: Health | None
    incident_id: UUID | None
    version: int


class IncidentView(Contract):
    id: UUID
    device_id: UUID
    opened_at: float
    closed_at: float | None
    stage: str
    stage_at: float
    old_boot_id: str | None
    session_id: UUID
    evidence: dict | None
    evidence_revision: int
    plan: Plan | None
    operation_id: UUID | None
    challenge: UUID | None
    verify_started: float | None
    verify_count: int
    outcome: str | None
    failure: str | None
    version: int


class ApprovalView(Contract):
    id: UUID
    incident_id: UUID
    digest: str
    plan: Plan
    expires_at: float
    decision: str | None
    actor: str | None
    decided_at: float | None
    version: int


class EventView(Contract):
    id: int
    at: float
    device_id: UUID | None
    incident_id: UUID | None
    kind: str
    payload: dict


class HeartbeatView(Contract):
    id: int
    device_id: UUID
    received_at: float
    payload: Heartbeat


class IncidentDetail(Contract):
    incident: IncidentView
    approvals: list[ApprovalView]
    events: list[EventView]
