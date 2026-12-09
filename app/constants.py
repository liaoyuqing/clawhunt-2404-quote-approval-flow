"""Domain constants shared by models, services, API layer and tests.

Keeping the literal values in one module means the API contract, the database
CHECK constraints and the tests can never drift apart.
"""

from __future__ import annotations

# --- quote status -----------------------------------------------------------
QUOTE_STATUS_DRAFT = "draft"
QUOTE_STATUS_PENDING = "pending_approval"
QUOTE_STATUS_APPROVED = "approved"
QUOTE_STATUS_REJECTED = "rejected"

# --- approval status --------------------------------------------------------
APPROVAL_STATUS_PENDING = "pending"
APPROVAL_STATUS_APPROVED = "approved"
APPROVAL_STATUS_REJECTED = "rejected"
APPROVAL_STATUS_WITHDRAWN = "withdrawn"

APPROVAL_STATUSES = (
    APPROVAL_STATUS_PENDING,
    APPROVAL_STATUS_APPROVED,
    APPROVAL_STATUS_REJECTED,
    APPROVAL_STATUS_WITHDRAWN,
)

# --- step action ------------------------------------------------------------
STEP_ACTION_PENDING = "pending"
STEP_ACTION_APPROVED = "approved"
STEP_ACTION_REJECTED = "rejected"
STEP_ACTION_SKIPPED = "skipped"

STEP_ACTIONS = (
    STEP_ACTION_PENDING,
    STEP_ACTION_APPROVED,
    STEP_ACTION_REJECTED,
    STEP_ACTION_SKIPPED,
)
SETTLED_STEP_ACTIONS = (
    STEP_ACTION_APPROVED,
    STEP_ACTION_REJECTED,
    STEP_ACTION_SKIPPED,
)

# --- tiers (approval route keys) -------------------------------------------
TIER_REP = "rep"
TIER_SITE_MANAGER = "site_manager"
TIER_REGIONAL_DIRECTOR = "regional_director"

# --- roles (S2-IAM role codes) ---------------------------------------------
ROLE_REP = "rep"
ROLE_SALES_MANAGER = "sales_manager"
ROLE_SITE_MANAGER = "site_manager"
ROLE_REGIONAL_DIRECTOR = "regional_director"

# --- outbox events ----------------------------------------------------------
EVENT_QUOTE_APPROVED = "quote.approved"

# --- business rules ---------------------------------------------------------
REP_WITHIN_AUTHORITY_COMMENT = "顾问权限内"
MIN_REJECT_COMMENT_LENGTH = 10
DEFAULT_APPROVAL_VALID_DAYS = 15
DEFAULT_REMIND_AFTER_HOURS = 24
DEFAULT_ESCALATE_AFTER_HOURS = 48

# --- tabs -------------------------------------------------------------------
TAB_TODO = "todo"
TAB_MINE = "mine"
TAB_DONE = "done"
TABS = (TAB_TODO, TAB_MINE, TAB_DONE)

# --- machine readable error codes ------------------------------------------
ERR_UNAUTHENTICATED = "UNAUTHENTICATED"
ERR_FORBIDDEN = "FORBIDDEN"
ERR_QUOTE_NOT_FOUND = "QUOTE_NOT_FOUND"
ERR_QUOTE_CHANGED = "QUOTE_CHANGED_SINCE_SUBMIT"
ERR_APPROVAL_CLOSED = "APPROVAL_CLOSED"
ERR_APPROVAL_IN_PROGRESS = "APPROVAL_IN_PROGRESS"
ERR_NOT_CURRENT_APPROVER = "NOT_CURRENT_APPROVER"
ERR_NOT_SUBMITTER = "NOT_SUBMITTER"
ERR_REJECT_REASON_TOO_SHORT = "REJECT_REASON_TOO_SHORT"
ERR_OUT_OF_AUTHORITY = "OUT_OF_AUTHORITY"
ERR_UNKNOWN_TIER = "UNKNOWN_TIER"
ERR_INVALID_TAB = "INVALID_TAB"
ERR_APPROVER_NOT_CONFIGURED = "APPROVER_NOT_CONFIGURED"
ERR_NO_PENDING_STEP = "NO_PENDING_STEP"
ERR_VALIDATION = "REQUEST_VALIDATION_FAILED"
