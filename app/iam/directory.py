"""S2-IAM integration seam (DirectoryProtocol).

The approval workflow needs three things from IAM and nothing else:

* resolve(org_id, site_id, role) -> user id   who holds a role for a scope
* get_roles(user_id) -> role codes            what the caller may sign as
* get_site_manager(site_id) -> user id        the 48h escalation recipient

In production the Protocol is backed by S2-IAM over HTTP; see README
"Integration points" for the two endpoints and their JSON fields.
InMemoryDirectory is the ticket-scoped stub: the ticket shared conventions
allow an interface stub while S2-IAM is delivered by another work item. It
resolves identity from data (explicit bindings), never from request headers,
and tests/test_identity_from_data.py proves the 403 and two-level paths follow
the approval step rows that were written from these lookups.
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


class DirectoryProtocol(Protocol):
    """The only IAM surface the approval service is allowed to use."""

    def resolve(
        self, org_id: uuid.UUID, site_id: uuid.UUID | None, role: str
    ) -> uuid.UUID:
        """Return the user id holding role for the given org/site scope."""

    def get_roles(self, user_id: uuid.UUID) -> tuple[str, ...]:
        """Return the role codes bound to user_id, from identity data."""

    def get_site_manager(self, site_id: uuid.UUID | None) -> uuid.UUID | None:
        """Return the site manager for site_id, or None when unconfigured."""


# Backwards-compatible name used by the rest of the codebase.
IamDirectory = DirectoryProtocol


class InMemoryDirectory:
    """Deterministic directory used by tests and local demos.

    Keys are (org_id, role) tuples; a None org key acts as a wildcard so a
    single fixture can serve every organisation. The reverse index used by
    get_roles() is derived from the same bindings, so roles are data too.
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

    def get_roles(self, user_id: uuid.UUID) -> tuple[str, ...]:
        roles = []
        for (_org_id, role), bound_user in self._mapping.items():
            if bound_user == user_id and role not in roles:
                roles.append(role)
        return tuple(sorted(roles))

    def get_site_manager(self, site_id: uuid.UUID | None) -> uuid.UUID | None:
        # The stub has one manager per role; a real directory queries S2-IAM
        # by site_id and may return None for a site without a manager.
        for (org_id, role), bound_user in sorted(
            self._mapping.items(), key=lambda item: (str(item[0][0]), item[0][1])
        ):
            if role == ROLE_SITE_MANAGER:
                return bound_user
        return None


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

    def get_roles(self, user_id: uuid.UUID) -> tuple[str, ...]:
        raise NotImplementedError(
            "Wire HttpIamDirectory to S2-IAM before running in production."
        )

    def get_site_manager(self, site_id: uuid.UUID | None) -> uuid.UUID | None:
        raise NotImplementedError(
            "Wire HttpIamDirectory to S2-IAM before running in production."
        )
