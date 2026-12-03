"""Named errors. Every refusal carries a code and a plain-language reason (Section 7.8)."""
from __future__ import annotations


class LedgerError(Exception):
    status = 400
    code = "error"

    def __init__(self, reason: str, code: str | None = None):
        super().__init__(reason)
        self.reason = reason
        if code:
            self.code = code


class Forbidden(LedgerError):
    """403: not authenticated, wrong role, or no access to the matter. Carries no item data."""
    status = 403
    code = "forbidden"


class NotFound(LedgerError):
    status = 404
    code = "not_found"


class GuardViolation(LedgerError):
    """409: the Workflow Controller refused an action (guards G1 to G11)."""
    status = 409
    code = "guard_violation"


class StaleVersion(GuardViolation):
    code = "stale_version"


class Invalid(LedgerError):
    """422: a required field is missing or malformed."""
    status = 422
    code = "invalid"


class TooLarge(LedgerError):
    status = 413
    code = "too_large"


class Unsupported(LedgerError):
    status = 415
    code = "unsupported_media_type"
