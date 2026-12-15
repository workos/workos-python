# @oagen-ignore-file
from __future__ import annotations

import asyncio
import json
import math
import os
import platform
import sys
import time
import uuid
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Sequence, Type, Union, cast, overload
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

if sys.version_info >= (3, 11):
    from typing import Self
else:
    from typing_extensions import Self

from ._types import _format_datetime
from ._credentials import (
    NO_CREDENTIALS,
    Credentials,
    StaticKeyCredentials,
    apply_snapshot,
)
from ._errors import (
    APIError,
    WorkOSError,
    ConfigurationError,
    RateLimitExceededError,
    ServerError,
    WorkOSConnectionError,
    WorkOSTimeoutError,
    STATUS_CODE_TO_ERROR,
    _AUTH_CODE_TO_ERROR,
)
from ._http import (
    AsyncHTTPClient,
    HTTPResponse,
    SyncHTTPClient,
    TransportConnectError,
    TransportError,
    TransportTimeout,
    record_request,
    resolve_async_backend,
    resolve_sync_backend,
)
from ._pagination import AsyncPage, ListMetadata, SyncPage
from ._types import D, Deserializable, RequestOptions

try:
    from importlib.metadata import version as _pkg_version

    VERSION = _pkg_version("workos")
except Exception:
    VERSION = "0.0.0"

RETRY_STATUS_CODES = {429, 500, 502, 503, 504}
MAX_RETRIES = 3
INITIAL_RETRY_DELAY = 1
MAX_RETRY_DELAY = 30
RETRY_MULTIPLIER = 2
# Upper bound on a server-provided Retry-After sleep, in seconds. Matches the
# Node SDK so an aggressive proxy or a far-future HTTP-date cannot stall the
# caller. The raw header value is still reported on RateLimitExceededError.
MAX_RETRY_AFTER = 60


# Segments that URL normalization treats structurally; never valid identifiers.
_INVALID_PATH_SEGMENTS = frozenset({"", ".", ".."})


def _user_agent() -> str:
    """The ``User-Agent`` every request from this SDK carries."""
    return f"WorkOS Python/{platform.python_version()} Python SDK/{VERSION}"


def _parse_issuer_env(value: str) -> Optional[Union[str, List[str]]]:
    issuers = [issuer.strip() for issuer in value.split(",")]
    issuers = [issuer for issuer in issuers if issuer]
    if not issuers:
        return None
    return issuers[0] if len(issuers) == 1 else issuers


class _BaseWorkOSClient:
    """Shared WorkOS client implementation."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        client_id: Optional[str] = None,
        base_url: Optional[str] = None,
        request_timeout: Optional[int] = None,
        jwt_leeway: float = 0.0,
        jwt_issuer: Optional[Union[str, Sequence[str]]] = None,
        max_retries: int = MAX_RETRIES,
        is_public: bool = False,
        credentials: Optional[Credentials] = None,
    ) -> None:
        if credentials is not None:
            if api_key:
                raise ValueError(
                    "WorkOS accepts either api_key or credentials, not both. "
                    "Remove api_key to authenticate with the credentials object."
                )
            if is_public:
                raise ValueError(
                    "A public client sends no credentials. "
                    "Remove credentials, or do not set is_public."
                )
        self._is_public = is_public
        self._credentials = credentials
        # Public clients (PKCE / browser / mobile / CLI) must never attach
        # an API key, even if WORKOS_API_KEY is present in the environment.
        # Neither must a client built with credentials: explicit credentials
        # win over the environment, and a failing credentials object never
        # falls back to a key.
        if is_public or credentials is not None:
            self._api_key: Optional[str] = None
        else:
            self._api_key = api_key or os.environ.get("WORKOS_API_KEY")
        self.client_id = client_id or os.environ.get("WORKOS_CLIENT_ID")
        if not self._api_key and not self.client_id and credentials is None:
            raise ValueError(
                "WorkOS requires either an API key or a client ID. "
                "Provide api_key / WORKOS_API_KEY for authenticated server-side usage, "
                "or client_id / WORKOS_CLIENT_ID for flows that require a client ID."
            )
        resolved_base_url = base_url or os.environ.get(
            "WORKOS_BASE_URL", "https://api.workos.com"
        )
        # Ensure base_url has a trailing slash for backward compatibility
        self._base_url = self._join_url(resolved_base_url, "")
        self._request_timeout = (
            request_timeout
            if request_timeout is not None
            else int(os.environ.get("WORKOS_REQUEST_TIMEOUT", "60"))
        )
        self._max_retries = max_retries
        self._jwt_leeway = jwt_leeway
        if jwt_issuer is None:
            env_issuer = os.environ.get("WORKOS_ISSUER")
            self._jwt_issuer: Optional[Union[str, Sequence[str]]] = (
                _parse_issuer_env(env_issuer) if env_issuer else None
            )
        else:
            self._jwt_issuer = jwt_issuer

    @property
    def base_url(self) -> str:
        """The base URL for API requests."""
        return self._base_url

    def build_url(
        self, path: Sequence[str], params: Optional[Dict[str, Any]] = None
    ) -> str:
        """Build a full URL with query parameters for redirect/authorization endpoints."""
        return self._join_url(
            self._base_url, self._encode_path(path), urlencode(params) if params else ""
        )

    @staticmethod
    def _join_url(base_url: str, path: str, query: str = "") -> str:
        """Append an encoded endpoint to the URL path, preserving URL components."""
        base = urlsplit(base_url)
        combined_query = "&".join(part for part in (base.query, query) if part)
        return urlunsplit(
            (
                base.scheme,
                base.netloc,
                f"{base.path.rstrip('/')}/{path}",
                combined_query,
                base.fragment,
            )
        )

    @staticmethod
    def _parse_retry_after(retry_after: Optional[str]) -> Optional[float]:
        """Parse Retry-After as RFC 9110 delay-seconds or an HTTP-date.

        Returns ``None`` for absent or unparseable values so callers fall back
        to exponential backoff. Delay-seconds must be a plain non-negative
        integer, which rejects forms ``float()`` would otherwise accept such as
        ``NaN``, ``Infinity`` or ``1e309``. The result is not capped here so
        :class:`RateLimitExceededError` reports what the server actually sent;
        :meth:`_calculate_retry_delay` bounds the sleep.
        """
        if not retry_after:
            return None
        value = retry_after.strip()
        if not value:
            return None
        if value.isdecimal():
            seconds = float(value)
            # A digit string long enough to overflow float parses as inf.
            return seconds if math.isfinite(seconds) else None
        try:
            retry_at = parsedate_to_datetime(value)
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max((retry_at - datetime.now(timezone.utc)).total_seconds(), 0.0)

    @staticmethod
    def _calculate_retry_delay(
        attempt: int, retry_after: Optional[str] = None
    ) -> float:
        """Calculate retry delay with exponential backoff and jitter.

        A valid Retry-After header wins over backoff but is capped at
        ``MAX_RETRY_AFTER`` so a huge value cannot overflow ``time.sleep`` or
        leave an async retry waiting indefinitely.
        """
        parsed_retry_after = _BaseWorkOSClient._parse_retry_after(retry_after)
        if parsed_retry_after is not None:
            return min(parsed_retry_after, float(MAX_RETRY_AFTER))
        delay = min(INITIAL_RETRY_DELAY * (RETRY_MULTIPLIER**attempt), MAX_RETRY_DELAY)
        return delay * (0.5 + random.random())

    def _resolve_base_url(self, request_options: Optional[RequestOptions]) -> str:
        if request_options:
            base_url = request_options.get("base_url")
            if base_url:
                return str(base_url)
        return self._base_url

    @staticmethod
    def _encode_path(path: Sequence[str]) -> str:
        """Percent-encode each path segment and join with ``/``.

        Callers pass each path component as a separate element (e.g.
        ``("organizations", organization_id)``). Each element is URL-encoded
        with ``safe=""`` so a caller-supplied id containing ``/``, ``?``,
        ``#``, or ``%`` cannot escape its intended segment.

        Percent-encoding alone does not cover dot segments: ``.`` is an
        unreserved character that :func:`urllib.parse.quote` leaves as-is, and
        HTTP clients such as httpx2 apply RFC 3986 dot-segment removal when they
        build the request URL, so a bare ``.`` or ``..`` segment would collapse the path onto the
        parent resource (for example, turning a DELETE of one connected account
        into a DELETE of the whole user). Empty, ``.`` and ``..`` segments are
        never valid WorkOS identifiers, so they are rejected with
        ``ValueError`` before any request is made. Together these checks are
        the structural protection against forged cross-resource API requests
        under the application's API key.

        A bare string would be silently iterable as a sequence of single
        characters; we reject it explicitly so a forgotten tuple wrapper at a
        call site fails loudly instead of producing a per-character URL.
        """
        if isinstance(path, str):
            raise TypeError(
                "path must be a sequence of segments (e.g. a tuple), not a str"
            )
        segments = [str(seg) for seg in path]
        for seg in segments:
            if seg in _INVALID_PATH_SEGMENTS:
                raise ValueError(
                    f"invalid URL path segment {seg!r}: path segments must be "
                    "non-empty and cannot be '.' or '..'"
                )
        return "/".join(quote(seg, safe="") for seg in segments)

    def _resolve_timeout(self, request_options: Optional[RequestOptions]) -> float:
        timeout = self._request_timeout
        if request_options:
            t = request_options.get("timeout")
            if isinstance(t, (int, float)):
                timeout = float(t)
        return timeout

    def _resolve_max_retries(self, request_options: Optional[RequestOptions]) -> int:
        if request_options:
            retries = request_options.get("max_retries")
            if isinstance(retries, int):
                return retries
        return self._max_retries

    @staticmethod
    def _query_value(value: Any) -> str:
        """Stringify one query value the way httpx does."""
        if value is True:
            return "true"
        if value is False:
            return "false"
        if value is None:
            return ""
        if isinstance(value, datetime):
            return _format_datetime(value)
        return str(value)

    @staticmethod
    def _encode_query(params: Optional[Dict[str, Any]]) -> str:
        """Encode query parameters into a query string.

        Mirrors httpx 0.28 so behavior is identical for every HTTP backend:
        booleans become ``true`` / ``false``, ``None`` becomes an empty value,
        lists and tuples repeat the key, everything else is ``str()``-ed.
        Generated resources rely on this for raw ``bool``, ``int`` and ``list``
        values.
        """
        if not params:
            return ""
        pairs: list[tuple[str, str]] = []
        for key, value in params.items():
            if isinstance(value, (list, tuple)):
                for item in cast(Sequence[Any], value):
                    pairs.append((key, _BaseWorkOSClient._query_value(item)))
            else:
                pairs.append((key, _BaseWorkOSClient._query_value(value)))
        return urlencode(pairs)

    @staticmethod
    def _encode_body(body: Optional[Dict[str, Any]]) -> Optional[bytes]:
        """Serialize a JSON body in httpx's compact form, or ``None`` for no body."""
        if body is None:
            return None
        return json.dumps(
            body,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
            default=_BaseWorkOSClient._json_default,
        ).encode("utf-8")

    @staticmethod
    def _json_default(value: Any) -> str:
        """Serialize values ``json.dumps`` does not handle natively."""
        if isinstance(value, datetime):
            return _format_datetime(value)
        raise TypeError(
            f"Object of type {type(value).__name__} is not JSON serializable"
        )

    def _build_request_url(
        self,
        path: Sequence[str],
        params: Optional[Dict[str, Any]],
        request_options: Optional[RequestOptions],
    ) -> str:
        return self._join_url(
            self._resolve_base_url(request_options),
            self._encode_path(path),
            self._encode_query(params),
        )

    def _require_api_key(self) -> str:
        if not self._api_key:
            raise ConfigurationError(
                "This operation requires a WorkOS API key. Provide api_key when instantiating the client "
                "or via the WORKOS_API_KEY environment variable."
            )
        return self._api_key

    def _client_secret(self, method: str) -> Optional[str]:
        """The API key, for a request that sends it as ``client_secret``.

        ``method`` is the name of the calling method, used in the error.

        Returns None for a client that has no API key, such as a public client
        in a PKCE flow; the caller then leaves the field out. A client that
        authenticates with credentials has no API key either, and can never
        make such a request, so this raises before anything is sent and before
        any token exchange.
        """
        if self._api_key:
            return self._api_key
        if self._credentials is not None:
            raise ConfigurationError(
                f"{method} needs an API key: this request sends it as the client "
                "secret. A client that authenticates with workload identity has "
                "no API key, so use a client built with one for this call."
            )
        return None

    def _require_client_id(self) -> str:
        if not self.client_id:
            raise ConfigurationError(
                "This operation requires a WorkOS client ID. Provide client_id when instantiating the client "
                "or via the WORKOS_CLIENT_ID environment variable."
            )
        return self.client_id

    def _request_credentials(
        self, request_options: Optional[RequestOptions]
    ) -> Credentials:
        """The credentials that authenticate one logical request.

        A credentials object passed to the client always applies: its headers
        overwrite any ``Authorization`` header on the request. With a static
        API key, an ``Authorization`` header passed in ``extra_headers`` has
        always won over the key, and still does.
        """
        if self._credentials is not None:
            return self._credentials
        if request_options:
            extra = request_options.get("extra_headers")
            if isinstance(extra, dict) and any(
                str(name).lower() == "authorization"
                for name in cast(Dict[str, str], extra)
            ):
                return NO_CREDENTIALS
        # Built per request so it follows the client's current API key.
        return StaticKeyCredentials(self._api_key)

    def _build_headers(
        self,
        method: str,
        idempotency_key: Optional[str],
        request_options: Optional[RequestOptions],
    ) -> Dict[str, str]:
        headers: Dict[str, str] = {
            "Content-Type": "application/json",
            "User-Agent": _user_agent(),
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        effective_idempotency_key = idempotency_key
        if effective_idempotency_key is None and request_options:
            request_option_idempotency_key = request_options.get("idempotency_key")
            if isinstance(request_option_idempotency_key, str):
                effective_idempotency_key = request_option_idempotency_key
        if effective_idempotency_key is None and method.lower() == "post":
            effective_idempotency_key = str(uuid.uuid4())
        if effective_idempotency_key:
            headers["Idempotency-Key"] = effective_idempotency_key
        if request_options:
            extra = request_options.get("extra_headers")
            if isinstance(extra, dict):
                headers.update(cast(Dict[str, str], extra))
        return headers

    def _deserialize_response(
        self, response: HTTPResponse, model: Optional[Type[Deserializable]]
    ) -> Any:
        if response.status_code == 204 or not response.content:
            return None
        try:
            data = response.json()
        except Exception:
            return None
        if model is not None:
            return model.from_dict(cast(Dict[str, Any], data))
        return data

    @staticmethod
    def _raise_error(response: HTTPResponse) -> None:
        """Raise an appropriate error based on the response status code."""
        request_id = response.headers.get("x-request-id", "")
        raw_body = response.text
        request_url = response.request_url
        request_method = response.request_method
        response_json: Optional[Dict[str, Any]] = None
        try:
            response_json = cast(Dict[str, Any], response.json())
            message: str = str(response_json.get("message", response.text))
            error = cast(Optional[str], response_json.get("error"))
            errors = response_json.get("errors")
            code: Optional[str] = (
                str(response_json["code"]) if "code" in response_json else None
            )
            error_description = cast(
                Optional[str], response_json.get("error_description")
            )
            param = cast(Optional[str], response_json.get("param"))
        except Exception:
            message = response.text
            error = None
            errors = None
            code = None
            error_description = None
            param = None

        error_class = STATUS_CODE_TO_ERROR.get(response.status_code)
        if error_class:
            if error_class is RateLimitExceededError:
                retry_after = _BaseWorkOSClient._parse_retry_after(
                    response.headers.get("Retry-After")
                )
                raise RateLimitExceededError(
                    message,
                    retry_after=retry_after,
                    request_id=request_id,
                    code=code,
                    param=param,
                    response=response,
                    response_json=response_json,
                    error=error,
                    errors=errors,
                    error_description=error_description,
                    raw_body=raw_body,
                    request_url=request_url,
                    request_method=request_method,
                )
            # Auth-flow dispatch for 403 responses: check code/error field
            # for specific auth-flow errors before falling through to generic class.
            if response.status_code == 403 and response_json is not None:
                auth_code = code or error
                if auth_code is not None:
                    auth_error_class = _AUTH_CODE_TO_ERROR.get(auth_code)
                    if auth_error_class is not None:
                        raise auth_error_class(
                            message,
                            request_id=request_id,
                            code=code,
                            param=param,
                            response=response,
                            response_json=response_json,
                            error=error,
                            errors=errors,
                            error_description=error_description,
                            raw_body=raw_body,
                            request_url=request_url,
                            request_method=request_method,
                        )

            raise error_class(
                message,
                request_id=request_id,
                code=code,
                param=param,
                response=response,
                response_json=response_json,
                error=error,
                errors=errors,
                error_description=error_description,
                raw_body=raw_body,
                request_url=request_url,
                request_method=request_method,
            )

        if response.status_code >= 500:
            raise ServerError(
                message,
                status_code=response.status_code,
                request_id=request_id,
                code=code,
                param=param,
                response=response,
                response_json=response_json,
                error=error,
                errors=errors,
                error_description=error_description,
                raw_body=raw_body,
                request_url=request_url,
                request_method=request_method,
            )

        raise APIError(
            message,
            status_code=response.status_code,
            request_id=request_id,
            code=code,
            param=param,
            response=response,
            response_json=response_json,
            error=error,
            errors=errors,
            error_description=error_description,
            raw_body=raw_body,
            request_url=request_url,
            request_method=request_method,
        )


class WorkOSClient(_BaseWorkOSClient):
    """Synchronous WorkOS API client."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        client_id: Optional[str] = None,
        base_url: Optional[str] = None,
        request_timeout: Optional[int] = None,
        jwt_leeway: float = 0.0,
        jwt_issuer: Optional[Union[str, Sequence[str]]] = None,
        max_retries: int = MAX_RETRIES,
        is_public: bool = False,
        http_client: Optional[SyncHTTPClient] = None,
        credentials: Optional[Credentials] = None,
    ) -> None:
        """Initialize the WorkOS client.

        Args:
            api_key: WorkOS API key. Falls back to the WORKOS_API_KEY environment variable.
            client_id: WorkOS client ID. Falls back to the WORKOS_CLIENT_ID environment variable.
            base_url: Base URL for API requests. Falls back to WORKOS_BASE_URL or "https://api.workos.com".
            request_timeout: HTTP request timeout in seconds. Falls back to WORKOS_REQUEST_TIMEOUT or 60.
            jwt_leeway: JWT clock skew leeway in seconds.
            jwt_issuer: Expected ``iss`` claim of session access tokens, or a list of
                accepted issuers. Falls back to the WORKOS_ISSUER environment variable
                (comma-separated for a list). When unset, the issuer is not validated.
            max_retries: Maximum number of retries for failed requests. Defaults to 3.
            is_public: When True, mark this client as public (PKCE / browser
                / mobile / CLI). The API key is forced to None and the
                ``WORKOS_API_KEY`` environment variable is ignored. Use
                ``create_public_client`` instead of setting this directly.
            http_client: HTTP client to send requests with. Accepts an
                ``httpx2.Client``, an ``httpx.Client``, or any object implementing
                :class:`workos.HTTPBackend`. Defaults to a new ``httpx2.Client``
                that this instance owns and closes. A client you pass in is
                never closed by the SDK.
            credentials: Credentials to authenticate with instead of an API key,
                such as :class:`workos.WorkloadIdentityCredentials`. They are
                resolved before every HTTP attempt. ``WORKOS_API_KEY`` is
                ignored when credentials are passed.

        Raises:
            ValueError: If neither api_key, client_id nor credentials is provided,
                directly or via environment variables; or if credentials are
                passed together with api_key or is_public.
            TypeError: If ``http_client`` is not a supported client type.
        """
        super().__init__(
            api_key=api_key,
            client_id=client_id,
            base_url=base_url,
            request_timeout=request_timeout,
            jwt_leeway=jwt_leeway,
            jwt_issuer=jwt_issuer,
            max_retries=max_retries,
            is_public=is_public,
            credentials=credentials,
        )
        self._backend, self._owns_http_client = resolve_sync_backend(
            http_client, self._request_timeout
        )
        # The process that sent the first request through the HTTP client, so
        # a forked process can tell whether it would share an earlier
        # process's connections.
        self._first_request_pid: Optional[int] = None

    def close(self) -> None:
        """Release the HTTP client if the SDK created it.

        A client passed in via ``http_client`` stays open; close it yourself.
        """
        if self._owns_http_client:
            self._backend.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    @overload
    def request(
        self,
        method: str,
        path: Sequence[str],
        *,
        model: Type[D],
        params: Optional[Dict[str, Any]] = ...,
        body: Optional[Dict[str, Any]] = ...,
        idempotency_key: Optional[str] = ...,
        request_options: Optional[RequestOptions] = ...,
    ) -> D: ...

    @overload
    def request(
        self,
        method: str,
        path: Sequence[str],
        *,
        model: None = ...,
        params: Optional[Dict[str, Any]] = ...,
        body: Optional[Dict[str, Any]] = ...,
        idempotency_key: Optional[str] = ...,
        request_options: Optional[RequestOptions] = ...,
    ) -> Optional[Dict[str, Any]]: ...

    def request(
        self,
        method: str,
        path: Sequence[str],
        *,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        model: Optional[Type[Deserializable]] = None,
        idempotency_key: Optional[str] = None,
        request_options: Optional[RequestOptions] = None,
    ) -> Any:
        """Make an HTTP request with retry logic."""
        url = self._build_request_url(path, params, request_options)
        headers = self._build_headers(method, idempotency_key, request_options)
        content = self._encode_body(body)
        timeout = self._resolve_timeout(request_options)
        max_retries = self._resolve_max_retries(request_options)
        credentials = self._request_credentials(request_options)
        # One 401 recovery per logical request. Set once, never cleared, however
        # many transport retries follow.
        recovery_used = False
        last_error: Optional[Exception] = None
        if self._first_request_pid is None:
            self._first_request_pid = os.getpid()
        record_request(self._backend)
        for attempt in range(max_retries + 1):
            try:
                # Resolved before every attempt, so a retry never sends a token
                # that expired while the request was backing off.
                snapshot = credentials.resolve(timeout=timeout)
                response = self._backend.request(
                    method.upper(),
                    url,
                    headers=apply_snapshot(headers, snapshot),
                    content=content,
                    timeout=timeout,
                )
                if (
                    response.status_code == 401
                    and snapshot.recoverable
                    and not recovery_used
                ):
                    # The API rejected this token. Discard that generation and
                    # resend once, with the same body and idempotency key and
                    # no backoff. Whatever comes back is handled as usual.
                    recovery_used = True
                    credentials.invalidate(snapshot.generation)
                    snapshot = credentials.resolve(timeout=timeout)
                    response = self._backend.request(
                        method.upper(),
                        url,
                        headers=apply_snapshot(headers, snapshot),
                        content=content,
                        timeout=timeout,
                    )
                if response.status_code in RETRY_STATUS_CODES and attempt < max_retries:
                    delay = self._calculate_retry_delay(
                        attempt, response.headers.get("Retry-After")
                    )
                    time.sleep(delay)
                    continue
                if response.status_code >= 400:
                    self._raise_error(response)
                return self._deserialize_response(response, model)
            except TransportTimeout as e:
                last_error = e
                if attempt < max_retries:
                    time.sleep(self._calculate_retry_delay(attempt))
                    continue
                raise WorkOSTimeoutError(f"Request timed out: {e}") from e
            except TransportConnectError as e:
                last_error = e
                if attempt < max_retries:
                    time.sleep(self._calculate_retry_delay(attempt))
                    continue
                raise WorkOSConnectionError(f"Connection failed: {e}") from e
            except TransportError as e:
                last_error = e
                if attempt < max_retries:
                    time.sleep(self._calculate_retry_delay(attempt))
                    continue
                raise WorkOSError(f"Network error: {e}") from e
        raise WorkOSError("Max retries exceeded") from last_error

    def request_raw(
        self,
        method: str,
        path: Sequence[str],
        *,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        request_options: Optional[RequestOptions] = None,
    ) -> Dict[str, Any]:
        """Make an HTTP request without model deserialization.

        Returns the raw JSON dict. Use this when you need the raw
        response without mapping through a model class.
        """
        result = self.request(
            method=method,
            path=path,
            params=params,
            body=body,
            idempotency_key=idempotency_key,
            request_options=request_options,
        )
        return result if isinstance(result, dict) else {}

    def request_list(
        self,
        method: str,
        path: Sequence[str],
        *,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        request_options: Optional[RequestOptions] = None,
    ) -> list[Dict[str, Any]]:
        """Make an HTTP request expecting a bare JSON array response.

        Returns the raw list of dicts. Use this for endpoints that return
        a JSON array instead of a paginated envelope.
        """
        result = self.request(
            method=method,
            path=path,
            params=params,
            body=body,
            idempotency_key=idempotency_key,
            request_options=request_options,
        )
        if not isinstance(result, list):
            raise WorkOSError(
                f"Expected array response from {method.upper()} /{'/'.join(path)}, got {type(result).__name__}"
            )
        return result

    def request_page(
        self,
        method: str,
        path: Sequence[str],
        *,
        model: Type[D],
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        request_options: Optional[RequestOptions] = None,
    ) -> SyncPage[D]:
        """Make an HTTP request that returns a paginated response."""
        raw = self.request(
            method=method,
            path=path,
            params=params,
            body=body,
            request_options=request_options,
        )
        data: Dict[str, Any] = raw if isinstance(raw, dict) else {}
        raw_items: list[Any] = cast(list[Any], data.get("data") or [])
        items: list[D] = [
            cast(D, model.from_dict(cast(Dict[str, Any], item))) for item in raw_items
        ]
        list_metadata = ListMetadata.from_dict(
            cast(Dict[str, Any], data.get("list_metadata", {}))
        )

        def _fetch(*, after: Optional[str] = None) -> SyncPage[D]:
            next_params = {**(params or {}), "after": after}
            next_params.pop("before", None)
            return self.request_page(
                method=method,
                path=path,
                model=model,
                params=next_params,
                body=body,
                request_options=request_options,
            )

        return SyncPage(data=items, list_metadata=list_metadata, _fetch_page=_fetch)


class AsyncWorkOSClient(_BaseWorkOSClient):
    """Asynchronous WorkOS API client."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        client_id: Optional[str] = None,
        base_url: Optional[str] = None,
        request_timeout: Optional[int] = None,
        jwt_leeway: float = 0.0,
        jwt_issuer: Optional[Union[str, Sequence[str]]] = None,
        max_retries: int = MAX_RETRIES,
        is_public: bool = False,
        http_client: Optional[AsyncHTTPClient] = None,
        credentials: Optional[Credentials] = None,
    ) -> None:
        """Initialize the async WorkOS client.

        Args:
            api_key: WorkOS API key. Falls back to the WORKOS_API_KEY environment variable.
            client_id: WorkOS client ID. Falls back to the WORKOS_CLIENT_ID environment variable.
            base_url: Base URL for API requests. Falls back to WORKOS_BASE_URL or "https://api.workos.com".
            request_timeout: HTTP request timeout in seconds. Falls back to WORKOS_REQUEST_TIMEOUT or 60.
            jwt_leeway: JWT clock skew leeway in seconds.
            jwt_issuer: Expected ``iss`` claim of session access tokens, or a list of
                accepted issuers. Falls back to the WORKOS_ISSUER environment variable
                (comma-separated for a list). When unset, the issuer is not validated.
            max_retries: Maximum number of retries for failed requests. Defaults to 3.
            http_client: HTTP client to send requests with. Accepts an
                ``httpx2.AsyncClient``, an ``httpx.AsyncClient``, or any object
                implementing :class:`workos.AsyncHTTPBackend`. Defaults to a new
                ``httpx2.AsyncClient`` that this instance owns and closes. A
                client you pass in is never closed by the SDK.
            credentials: Credentials to authenticate with instead of an API key,
                such as :class:`workos.WorkloadIdentityCredentials`. They are
                resolved before every HTTP attempt. ``WORKOS_API_KEY`` is
                ignored when credentials are passed.

        Raises:
            ValueError: If neither api_key, client_id nor credentials is provided,
                directly or via environment variables; or if credentials are
                passed together with api_key or is_public.
            TypeError: If ``http_client`` is not a supported client type.
        """
        super().__init__(
            api_key=api_key,
            client_id=client_id,
            base_url=base_url,
            request_timeout=request_timeout,
            jwt_leeway=jwt_leeway,
            jwt_issuer=jwt_issuer,
            max_retries=max_retries,
            is_public=is_public,
            credentials=credentials,
        )
        self._backend, self._owns_http_client = resolve_async_backend(
            http_client, self._request_timeout
        )
        # The process that sent the first request through the HTTP client, so
        # a forked process can tell whether it would share an earlier
        # process's connections.
        self._first_request_pid: Optional[int] = None

    async def close(self) -> None:
        """Release the HTTP client if the SDK created it.

        A client passed in via ``http_client`` stays open; close it yourself.
        """
        if self._owns_http_client:
            await self._backend.close()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close()

    @overload
    async def request(
        self,
        method: str,
        path: Sequence[str],
        *,
        model: Type[D],
        params: Optional[Dict[str, Any]] = ...,
        body: Optional[Dict[str, Any]] = ...,
        idempotency_key: Optional[str] = ...,
        request_options: Optional[RequestOptions] = ...,
    ) -> D: ...

    @overload
    async def request(
        self,
        method: str,
        path: Sequence[str],
        *,
        model: None = ...,
        params: Optional[Dict[str, Any]] = ...,
        body: Optional[Dict[str, Any]] = ...,
        idempotency_key: Optional[str] = ...,
        request_options: Optional[RequestOptions] = ...,
    ) -> Optional[Dict[str, Any]]: ...

    async def request(
        self,
        method: str,
        path: Sequence[str],
        *,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        model: Optional[Type[Deserializable]] = None,
        idempotency_key: Optional[str] = None,
        request_options: Optional[RequestOptions] = None,
    ) -> Any:
        """Make an async HTTP request with retry logic."""
        url = self._build_request_url(path, params, request_options)
        headers = self._build_headers(method, idempotency_key, request_options)
        content = self._encode_body(body)
        timeout = self._resolve_timeout(request_options)
        max_retries = self._resolve_max_retries(request_options)
        credentials = self._request_credentials(request_options)
        # One 401 recovery per logical request. Set once, never cleared, however
        # many transport retries follow.
        recovery_used = False
        last_error: Optional[Exception] = None
        if self._first_request_pid is None:
            self._first_request_pid = os.getpid()
        record_request(self._backend)
        for attempt in range(max_retries + 1):
            try:
                # Resolved before every attempt, so a retry never sends a token
                # that expired while the request was backing off.
                snapshot = await credentials.aresolve(timeout=timeout)
                response = await self._backend.request(
                    method.upper(),
                    url,
                    headers=apply_snapshot(headers, snapshot),
                    content=content,
                    timeout=timeout,
                )
                if (
                    response.status_code == 401
                    and snapshot.recoverable
                    and not recovery_used
                ):
                    # The API rejected this token. Discard that generation and
                    # resend once, with the same body and idempotency key and
                    # no backoff. Whatever comes back is handled as usual.
                    recovery_used = True
                    credentials.invalidate(snapshot.generation)
                    snapshot = await credentials.aresolve(timeout=timeout)
                    response = await self._backend.request(
                        method.upper(),
                        url,
                        headers=apply_snapshot(headers, snapshot),
                        content=content,
                        timeout=timeout,
                    )
                if response.status_code in RETRY_STATUS_CODES and attempt < max_retries:
                    delay = self._calculate_retry_delay(
                        attempt, response.headers.get("Retry-After")
                    )
                    await asyncio.sleep(delay)
                    continue
                if response.status_code >= 400:
                    self._raise_error(response)
                return self._deserialize_response(response, model)
            except TransportTimeout as e:
                last_error = e
                if attempt < max_retries:
                    await asyncio.sleep(self._calculate_retry_delay(attempt))
                    continue
                raise WorkOSTimeoutError(f"Request timed out: {e}") from e
            except TransportConnectError as e:
                last_error = e
                if attempt < max_retries:
                    await asyncio.sleep(self._calculate_retry_delay(attempt))
                    continue
                raise WorkOSConnectionError(f"Connection failed: {e}") from e
            except TransportError as e:
                last_error = e
                if attempt < max_retries:
                    await asyncio.sleep(self._calculate_retry_delay(attempt))
                    continue
                raise WorkOSError(f"Network error: {e}") from e
        raise WorkOSError("Max retries exceeded") from last_error

    async def request_raw(
        self,
        method: str,
        path: Sequence[str],
        *,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        request_options: Optional[RequestOptions] = None,
    ) -> Dict[str, Any]:
        """Make an async HTTP request without model deserialization.

        Returns the raw JSON dict. Use this when you need the raw
        response without mapping through a model class.
        """
        result = await self.request(
            method=method,
            path=path,
            params=params,
            body=body,
            idempotency_key=idempotency_key,
            request_options=request_options,
        )
        return result if isinstance(result, dict) else {}

    async def request_list(
        self,
        method: str,
        path: Sequence[str],
        *,
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        request_options: Optional[RequestOptions] = None,
    ) -> list[Dict[str, Any]]:
        """Make an async HTTP request expecting a bare JSON array response.

        Returns the raw list of dicts. Use this for endpoints that return
        a JSON array instead of a paginated envelope.
        """
        result = await self.request(
            method=method,
            path=path,
            params=params,
            body=body,
            idempotency_key=idempotency_key,
            request_options=request_options,
        )
        if not isinstance(result, list):
            raise WorkOSError(
                f"Expected array response from {method.upper()} /{'/'.join(path)}, got {type(result).__name__}"
            )
        return result

    async def request_page(
        self,
        method: str,
        path: Sequence[str],
        *,
        model: Type[D],
        params: Optional[Dict[str, Any]] = None,
        body: Optional[Dict[str, Any]] = None,
        request_options: Optional[RequestOptions] = None,
    ) -> AsyncPage[D]:
        """Make an async HTTP request that returns a paginated response."""
        raw = await self.request(
            method=method,
            path=path,
            params=params,
            body=body,
            request_options=request_options,
        )
        data: Dict[str, Any] = raw if isinstance(raw, dict) else {}
        raw_items: list[Any] = cast(list[Any], data.get("data") or [])
        items: list[D] = [
            cast(D, model.from_dict(cast(Dict[str, Any], item))) for item in raw_items
        ]
        list_metadata = ListMetadata.from_dict(
            cast(Dict[str, Any], data.get("list_metadata", {}))
        )

        async def _fetch(*, after: Optional[str] = None) -> AsyncPage[D]:
            next_params = {**(params or {}), "after": after}
            next_params.pop("before", None)
            return await self.request_page(
                method=method,
                path=path,
                model=model,
                params=next_params,
                body=body,
                request_options=request_options,
            )

        return AsyncPage(data=items, list_metadata=list_metadata, _fetch_page=_fetch)
