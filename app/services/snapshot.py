"""Quote snapshot hashing.

The approval must not be signed while the numbers it was submitted with have
changed. We hash the mutable commercial fields only -- deliberately excluding
updated_at, status and valid_until, because an unrelated write must not turn a
legitimate approval into a 409.

serialise -> json.dumps(sort_keys=True, separators=(",", ":")) -> sha256 hex.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.models.quote import SalesQuote

SNAPSHOT_FIELDS: tuple[str, ...] = (
    "unit_id",
    "seat_count",
    "lease_months",
    "list_amount_cents",
    "discount_bps",
    "manual_discount_bps",
    "free_rent_days",
    "total_cents",
)


def snapshot_payload(quote: SalesQuote) -> dict[str, Any]:
    """Extract the fields that make an approval meaningful."""
    payload: dict[str, Any] = {}
    for field in SNAPSHOT_FIELDS:
        value = getattr(quote, field)
        if isinstance(value, str):
            value = value.strip()
        payload[field] = value
    return payload


def canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def calc_snapshot(quote: SalesQuote) -> str:
    """SHA-256 of the canonical payload, stored in snapshot_hash."""
    return hashlib.sha256(canonical_json(snapshot_payload(quote)).encode("utf-8")).hexdigest()
