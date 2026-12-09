"""S2-IAM integration seam.

The approval workflow needs exactly one thing from IAM: which user holds a
given role for this organisation/site. In production that is an HTTP call to
S2-IAM; for this ticket it is a pluggable directory so tests can pin user ids
and the rest of the system can run before the IAM ticket merges.

Integration point (see README): replace HttpIamDirectory with the real client,
or provide the same Protocol backed by a local cache. Nothing else in the
codebase knows about IAM.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from app.constants import ERR_APPROVER_NOT_CONFIGURED, ROLE_SITE_MANAGER
from app.core.errors import ApiError


@dataclass(frozen=True)
class Principal:
    """Authenticated caller, injected by the trusted gateway."""

    user_id: uuid.UUID
    org_id: uuid.UUID
    role: str = ""
    site_id: uuid.UUID | None = None

    @property
    def is_site_manager(self) -> bool:
        return self.role == ROLE_SITE_MANAGER


class IamDirectory(Protocol):
    def resolve(
        self, org_id: uuid.UUID, site_id: uuid.UUID | None, role: str
    ) -> uuid.UUID:
        """Return the user id holding the role for the given scope."""


class InMemoryDirectory:
    """Deterministic directory used by tests and local demos.

    Keys are (org_id, role) tuples; a None org key acts as a wildcard so a
    single fixture can serve every organisation.
    """

    def __init__(
        self, mapping: dict[tuple[uuid.UUID | None, str], uuid.UUID] | None = None
    ) -> None:
        self._mapping = dict(mapping or {})

    def bind(self, org_id: uuid.UUID | None, role: str, user_id: uuid.UUID) -> None:
        self._mapping[(org_id, role)] = user_id

    def resolve(
        self, org_id: uuid.UUID, site_id: uuid.UUID | None, role: str
    ) -> uuid.UUID:
        for key in ((org_id, role), (None, role)):
            if key in self._mapping:
                return self._mapping[key]
        raise ApiError(
            422,
            ERR_APPROVER_NOT_CONFIGURED,
            "no user is configured for role " + role + " in this organisation",
            role=role,
        )


class HttpIamDirectory:
    """Placeholder for the real S2-IAM client.

    Deliberately not implemented: the ticket allows an interface stub for
    S2-IAM, and a half-working HTTP client would be worse than an explicit
    seam. See README section Integration points.
    """

    def resolve(
        self, org_id: uuid.UUID, site_id: uuid.UUID | None, role: str
    ) -> uuid.UUID:
        raise NotImplementedError(
            "Wire HttpIamDirectory to S2-IAM before running in production."
        )
