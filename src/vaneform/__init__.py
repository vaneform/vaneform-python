"""Official Python SDK for the Vaneform Website Traffic & Domain Intelligence API."""

from .client import AsyncVaneformClient, DEFAULT_BASE_URL, DEFAULT_TIMEOUT, VaneformClient
from .exceptions import (
    APIError,
    AuthenticationError,
    InsufficientCreditsError,
    RateLimitError,
    VaneformError,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "DEFAULT_BASE_URL",
    "DEFAULT_TIMEOUT",
    "VaneformClient",
    "AsyncVaneformClient",
    "VaneformError",
    "APIError",
    "AuthenticationError",
    "RateLimitError",
    "InsufficientCreditsError",
]
