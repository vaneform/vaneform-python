"""Sync and async HTTP clients for the Vaneform API."""

from __future__ import annotations

import os
from typing import Any, Mapping, Sequence
from urllib.parse import quote

import httpx

from .exceptions import (
    APIError,
    AuthenticationError,
    InsufficientCreditsError,
    RateLimitError,
)

DEFAULT_BASE_URL = "https://vaneform.com"
DEFAULT_TIMEOUT = 30.0
SDK_USER_AGENT = "vaneform-python/0.1.0"

_CREDIT_EXHAUSTED_CODES = frozenset(
    {
        "credits_exhausted",
        "bulk_traffic_quota_exhausted",
    }
)


def _parse_retry_after(headers: httpx.Headers) -> int | None:
    raw = headers.get("retry-after")
    if raw is None:
        return None
    try:
        value = int(raw.strip())
    except ValueError:
        return None
    return value if value >= 0 else None


def _build_api_exception(response: httpx.Response) -> APIError:
    status_code = response.status_code
    retry_after = _parse_retry_after(response.headers)
    request_id = response.headers.get("request-id")

    parsed_body: dict[str, Any] | None = None
    try:
        payload = response.json()
        if isinstance(payload, dict):
            parsed_body = payload
    except ValueError:
        parsed_body = None

    error_obj = parsed_body.get("error") if parsed_body else None
    if isinstance(error_obj, dict):
        code = error_obj.get("code") if isinstance(error_obj.get("code"), str) else None
        message = (
            error_obj.get("message")
            if isinstance(error_obj.get("message"), str) and error_obj.get("message")
            else f"Vaneform API returned HTTP {status_code}."
        )
        if isinstance(error_obj.get("request_id"), str):
            request_id = error_obj["request_id"]
        docs_url = (
            error_obj.get("docs_url") if isinstance(error_obj.get("docs_url"), str) else None
        )
        upgrade_url = (
            error_obj.get("upgrade_url")
            if isinstance(error_obj.get("upgrade_url"), str)
            else None
        )
    else:
        code = None
        docs_url = None
        upgrade_url = None
        text = response.text.strip()
        message = (
            f"Vaneform API returned HTTP {status_code}: {text[:200]}"
            if text
            else f"Vaneform API returned HTTP {status_code}."
        )

    kwargs: dict[str, Any] = {
        "status_code": status_code,
        "code": code,
        "request_id": request_id,
        "docs_url": docs_url,
        "upgrade_url": upgrade_url,
        "retry_after": retry_after,
        "response_body": parsed_body,
    }

    if status_code == 401:
        return AuthenticationError(message, **kwargs)
    if status_code == 402:
        return InsufficientCreditsError(message, **kwargs)
    if status_code == 429:
        if code in _CREDIT_EXHAUSTED_CODES:
            return InsufficientCreditsError(message, **kwargs)
        return RateLimitError(message, **kwargs)
    return APIError(message, **kwargs)


def _decode_json_response(response: httpx.Response) -> dict[str, Any]:
    if response.status_code >= 400:
        raise _build_api_exception(response)
    try:
        data = response.json()
    except ValueError as exc:
        raise APIError(
            f"Vaneform API returned invalid JSON (HTTP {response.status_code}).",
            status_code=response.status_code,
            request_id=response.headers.get("request-id"),
        ) from exc
    if not isinstance(data, dict):
        raise APIError(
            f"Unexpected response type from Vaneform API: expected JSON object, got {type(data).__name__}.",
            status_code=response.status_code,
            request_id=response.headers.get("request-id"),
        )
    return data


def _require_non_empty(value: str, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


def _normalize_domains_list(domains: Sequence[str]) -> list[str]:
    if isinstance(domains, (str, bytes)):
        raise TypeError("domains must be a sequence of domain strings, not a single string.")
    cleaned = [item.strip() for item in domains if isinstance(item, str) and item.strip()]
    if len(cleaned) != len(domains):
        raise ValueError("Every entry in domains must be a non-empty string.")
    if not cleaned:
        raise ValueError("domains must contain at least one domain.")
    return cleaned


def _normalize_compare_query(domains: str | Sequence[str]) -> str:
    if isinstance(domains, str):
        return _require_non_empty(domains, "domains")
    return ",".join(_normalize_domains_list(domains))


class _BaseVaneformClient:
    """Shared configuration and request builders for sync and async Vaneform clients."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        resolved_key = (api_key if api_key is not None else os.environ.get("VANEFORM_API_KEY", "")).strip()
        if not resolved_key:
            raise AuthenticationError(
                "Missing Vaneform API key. Pass api_key=... or set the VANEFORM_API_KEY environment variable."
            )
        cleaned_base = base_url.strip().rstrip("/")
        if not cleaned_base:
            raise ValueError("base_url must not be empty.")

        self._api_key = resolved_key
        self._base_url = cleaned_base
        self._timeout = timeout
        merged_headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "User-Agent": SDK_USER_AGENT,
        }
        if headers:
            merged_headers.update(headers)
        self._headers = merged_headers

    @property
    def base_url(self) -> str:
        """Configured Vaneform API base URL without trailing slash."""
        return self._base_url

    @staticmethod
    def _lookup_traffic_args(domain: str) -> tuple[str, dict[str, str]]:
        return "/api/v1/traffic/lookup", {"domain": _require_non_empty(domain, "domain")}

    @staticmethod
    def _bulk_traffic_args(
        domains: Sequence[str],
        *,
        idempotency_key: str | None = None,
    ) -> tuple[str, dict[str, Any], dict[str, str] | None]:
        cleaned_domains = _normalize_domains_list(domains)
        extra_headers: dict[str, str] | None = None
        if idempotency_key is not None:
            extra_headers = {
                "Idempotency-Key": _require_non_empty(idempotency_key, "idempotency_key")
            }
        return "/api/v1/traffic/bulk", {"domains": cleaned_domains}, extra_headers

    @staticmethod
    def _get_domain_args(
        domain: str,
        *,
        include: str | Sequence[str] | None = None,
    ) -> tuple[str, dict[str, str] | None]:
        cleaned = _require_non_empty(domain, "domain")
        path = f"/api/v1/domains/{quote(cleaned, safe='')}"
        params: dict[str, str] | None = None
        if include is not None:
            if isinstance(include, str):
                inc = include.strip()
            else:
                inc = ",".join(part.strip() for part in include if part and part.strip())
            if inc:
                params = {"include": inc}
        return path, params

    @staticmethod
    def _compare_domains_args(
        domains: str | Sequence[str],
        *,
        view: str | None = None,
        mode: str | None = None,
    ) -> tuple[str, dict[str, str]]:
        params: dict[str, str] = {"q": _normalize_compare_query(domains)}
        if view is not None and view.strip():
            params["view"] = view.strip()
        if mode is not None and mode.strip():
            params["mode"] = mode.strip()
        return "/api/v1/bulk", params

    @staticmethod
    def _get_keyword_args(
        query: str,
        *,
        country: str | None = None,
    ) -> tuple[str, dict[str, str]]:
        params: dict[str, str] = {"q": _require_non_empty(query, "query")}
        if country is not None and country.strip():
            params["country"] = country.strip()
        return "/api/v1/keyword", params


class VaneformClient(_BaseVaneformClient):
    """Synchronous client for the Vaneform Website Traffic & Domain Intelligence API."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        headers: Mapping[str, str] | None = None,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        super().__init__(api_key, base_url=base_url, timeout=timeout, headers=headers)
        if client is not None:
            self._client = client
            self._owns_client = False
        else:
            self._client = httpx.Client(
                base_url=self._base_url,
                headers=self._headers,
                timeout=self._timeout,
                transport=transport,
            )
            self._owns_client = True

    def __enter__(self) -> VaneformClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client if owned by this instance."""
        if self._owns_client:
            self._client.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        request_headers = (
            {**self._headers, **headers} if not self._owns_client and headers else
            self._headers if not self._owns_client else
            headers
        )
        url = path if self._owns_client else f"{self._base_url}{path}"
        response = self._client.request(
            method,
            url,
            params=params,
            json=json,
            headers=request_headers,
        )
        return _decode_json_response(response)

    def lookup_traffic(self, domain: str) -> dict[str, Any]:
        """Look up live monthly website traffic metrics for a single domain."""
        path, params = self._lookup_traffic_args(domain)
        return self._request("GET", path, params=params)

    def bulk_traffic(
        self,
        domains: Sequence[str],
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Batch look up monthly website traffic metrics for up to 100 domains."""
        path, payload, extra_headers = self._bulk_traffic_args(
            domains, idempotency_key=idempotency_key
        )
        return self._request("POST", path, json=payload, headers=extra_headers)

    def get_domain(
        self,
        domain: str,
        *,
        include: str | Sequence[str] | None = None,
    ) -> dict[str, Any]:
        """Read a domain snapshot. Free and Pro check cached data first. When requested, missing monthly visits and missing or expired registration records are checked independently."""
        path, params = self._get_domain_args(domain, include=include)
        return self._request("GET", path, params=params)

    def compare_domains(
        self,
        domains: str | Sequence[str],
        *,
        view: str | None = None,
        mode: str | None = None,
    ) -> dict[str, Any]:
        """Compare multiple domains side by side (scale + registry)."""
        path, params = self._compare_domains_args(domains, view=view, mode=mode)
        return self._request("GET", path, params=params)

    def get_keyword(
        self,
        query: str,
        *,
        country: str | None = None,
    ) -> dict[str, Any]:
        """Read keyword search demand and Google SERP occupancy (Pro plan)."""
        path, params = self._get_keyword_args(query, country=country)
        return self._request("GET", path, params=params)

    def get_account(self) -> dict[str, Any]:
        """Read current plan tier, daily lookup quota, and credit balances."""
        return self._request("GET", "/api/v1/account")


class AsyncVaneformClient(_BaseVaneformClient):
    """Asynchronous client for the Vaneform Website Traffic & Domain Intelligence API."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float | httpx.Timeout | None = DEFAULT_TIMEOUT,
        headers: Mapping[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(api_key, base_url=base_url, timeout=timeout, headers=headers)
        if client is not None:
            self._client = client
            self._owns_client = False
        else:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                headers=self._headers,
                timeout=self._timeout,
                transport=transport,
            )
            self._owns_client = True

    async def __aenter__(self) -> AsyncVaneformClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying async HTTP client if owned by this instance."""
        if self._owns_client:
            await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        request_headers = (
            {**self._headers, **headers} if not self._owns_client and headers else
            self._headers if not self._owns_client else
            headers
        )
        url = path if self._owns_client else f"{self._base_url}{path}"
        response = await self._client.request(
            method,
            url,
            params=params,
            json=json,
            headers=request_headers,
        )
        return _decode_json_response(response)

    async def lookup_traffic(self, domain: str) -> dict[str, Any]:
        """Look up live monthly website traffic metrics for a single domain."""
        path, params = self._lookup_traffic_args(domain)
        return await self._request("GET", path, params=params)

    async def bulk_traffic(
        self,
        domains: Sequence[str],
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Batch look up monthly website traffic metrics for up to 100 domains."""
        path, payload, extra_headers = self._bulk_traffic_args(
            domains, idempotency_key=idempotency_key
        )
        return await self._request("POST", path, json=payload, headers=extra_headers)

    async def get_domain(
        self,
        domain: str,
        *,
        include: str | Sequence[str] | None = None,
    ) -> dict[str, Any]:
        """Read a domain snapshot. Free and Pro check cached data first. When requested, missing monthly visits and missing or expired registration records are checked independently."""
        path, params = self._get_domain_args(domain, include=include)
        return await self._request("GET", path, params=params)

    async def compare_domains(
        self,
        domains: str | Sequence[str],
        *,
        view: str | None = None,
        mode: str | None = None,
    ) -> dict[str, Any]:
        """Compare multiple domains side by side (scale + registry)."""
        path, params = self._compare_domains_args(domains, view=view, mode=mode)
        return await self._request("GET", path, params=params)

    async def get_keyword(
        self,
        query: str,
        *,
        country: str | None = None,
    ) -> dict[str, Any]:
        """Read keyword search demand and Google SERP occupancy (Pro plan)."""
        path, params = self._get_keyword_args(query, country=country)
        return await self._request("GET", path, params=params)

    async def get_account(self) -> dict[str, Any]:
        """Read current plan tier, daily lookup quota, and credit balances."""
        return await self._request("GET", "/api/v1/account")
