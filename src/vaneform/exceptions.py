"""Exceptions for the Vaneform Python SDK."""

from __future__ import annotations

from typing import Any


class VaneformError(Exception):
    """Base exception for all errors raised by the Vaneform SDK."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        request_id: str | None = None,
        docs_url: str | None = None,
        upgrade_url: str | None = None,
        retry_after: int | None = None,
        response_body: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.request_id = request_id
        self.docs_url = docs_url
        self.upgrade_url = upgrade_url
        self.retry_after = retry_after
        self.response_body = response_body


class APIError(VaneformError):
    """Raised when the Vaneform API returns an error HTTP response."""


class AuthenticationError(APIError):
    """Raised when the API key is missing, malformed, or invalid (HTTP 401)."""


class RateLimitError(APIError):
    """Raised when per-key or bulk rate/concurrency limits are exceeded (HTTP 429)."""


class InsufficientCreditsError(APIError):
    """Raised when research or bulk traffic credits are exhausted (HTTP 402 or quota 429)."""
