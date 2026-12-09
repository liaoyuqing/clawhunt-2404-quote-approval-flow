"""Wire format for the approval endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SubmitIn(BaseModel):
    """Body of POST /api/sales/quotes/{qid}/submit."""

    model_config = ConfigDict(extra="forbid")

    tier: str | None = Field(
        default=None,
        max_length=30,
        description="Override the quote tier; defaults to sales_quotes.tier.",
    )


class ActionIn(BaseModel):
    """Body of approve / reject. comment is optional for approve, required for reject."""

    model_config = ConfigDict(extra="forbid")

    comment: str | None = Field(default=None, max_length=2000)


class StepOut(BaseModel):
    step_no: int
    approver_id: uuid.UUID
    approver_role: str
    action: str
    comment: str | None
    acted_at: datetime | None
    client_ip: str | None
    pending_since: datetime
    reminded_at: datetime | None
    escalated_at: datetime | None


class QuoteBrief(BaseModel):
    id: uuid.UUID
    code: str
    tier: str
    status: str
    total_cents: int
    valid_until: datetime | None


class ApprovalSummary(BaseModel):
    id: uuid.UUID
    quote_id: uuid.UUID
    quote_code: str | None
    revision: int
    tier: str
    status: str
    submitted_by: uuid.UUID
    submitted_at: datetime
    valid_until: datetime | None
    current_step_no: int | None
    current_approver_id: uuid.UUID | None
    total_steps: int
    snapshot_hash: str


class ApprovalDetail(ApprovalSummary):
    steps: list[StepOut]
    quote: QuoteBrief


class ApprovalPage(BaseModel):
    items: list[ApprovalSummary]
    total: int
    page: int
    page_size: int


class ReminderScanResult(BaseModel):
    approvals_scanned: int
    reminded: int
    escalated: int
    now: datetime
