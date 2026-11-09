from typing import Any


class PlatformError(Exception):
    """A Shopify/Meta call failed. `code` is stable and machine-readable; `details` carries the platform's
    own fields (Meta: code, error_subcode, error_user_title, error_user_msg, blame fields, fbtrace_id)."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 400,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.retryable = code, message, status, retryable
        self.details = details or {}

    def as_dict(self) -> dict[str, object]:
        out: dict[str, object] = {"code": self.code, "message": self.message, "retryable": self.retryable}
        if self.details:
            out["details"] = self.details
        return out
