"""Notification seam (stub per ticket scope).

The timeout scanner must prove whom it notifies, not that an SMS landed. Two
implementations:

* InMemoryNotifier -- records every call, used by tests.
* HttpNotifier -- POSTs to NOTIFY_BASE_URL when configured.

No third-party SDK is used (the ticket forbids SDKs that ship data abroad).
"""

from __future__ import annotations

import json
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

NOTIFY_KIND_REMINDER = "approval_reminder"
NOTIFY_KIND_ESCALATION = "approval_escalation"


@dataclass(frozen=True)
class Notification:
    kind: str
    target_role: str
    target_user_id: uuid.UUID | None
    approval_id: uuid.UUID
    quote_id: uuid.UUID
    step_no: int
    org_id: uuid.UUID
    site_id: uuid.UUID | None
    message: str
    sent_at: datetime
    extra: dict[str, Any] = field(default_factory=dict)

    def as_payload(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "target_role": self.target_role,
            "target_user_id": (
                str(self.target_user_id) if self.target_user_id else None
            ),
            "approval_id": str(self.approval_id),
            "quote_id": str(self.quote_id),
            "step_no": self.step_no,
            "org_id": str(self.org_id),
            "site_id": str(self.site_id) if self.site_id else None,
            "message": self.message,
            "sent_at": self.sent_at.isoformat(),
            **self.extra,
        }


class Notifier(Protocol):
    def send(self, notification: Notification) -> None:
        ...


class InMemoryNotifier:
    """Records notifications in order; used by tests and local runs."""

    def __init__(self) -> None:
        self.calls: list[Notification] = []

    def send(self, notification: Notification) -> None:
        self.calls.append(notification)

    def clear(self) -> None:
        self.calls.clear()

    def by_kind(self, kind: str) -> list[Notification]:
        return [call for call in self.calls if call.kind == kind]


class HttpNotifier:
    """Minimal JSON POST to the notification gateway (stdlib only)."""

    def __init__(self, base_url: str, timeout: float = 5.0) -> None:
        self._url = base_url.rstrip("/") + "/notifications"
        self._timeout = timeout

    def send(self, notification: Notification) -> None:
        body = json.dumps(notification.as_payload()).encode("utf-8")
        request = urllib.request.Request(
            self._url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self._timeout) as response:
            response.read()
