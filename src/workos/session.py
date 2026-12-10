# @oagen-ignore-file
# This file is hand-maintained. Session management (sealed cookies, JWT
# validation, JWKS) is client-side logic that cannot be generated from the
# OpenAPI spec.

from __future__ import annotations

import asyncio
import json
import math
import platform
import threading
import time
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from typing import (
    TYPE_CHECKING,
    Any,
    Dict,
    List,
    Optional,
    Sequence,
    Union,
    cast,
)

import jwt
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.types import PublicKeyTypes
from jwt import PyJWK, PyJWKClient, PyJWKSet
from jwt.algorithms import HMACAlgorithm, NoneAlgorithm, get_default_algorithms

from ._base_client import VERSION as _SDK_VERSION
from ._errors import (
    AuthenticationError,
    AuthenticationMethodNotAllowedError,
    EmailVerificationRequiredError,
    MfaChallengeError,
    MfaEnrollmentError,
    OrganizationAuthMethodsRequiredError,
    OrganizationSelectionRequiredError,
    RadarChallengeError,
    SsoRequiredError,
    WorkOSConnectionError,
    WorkOSTimeoutError,
)

if TYPE_CHECKING:
    from ._client import AsyncWorkOSClient, WorkOSClient


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


class AuthenticateWithSessionCookieFailureReason(Enum):
    INVALID_JWT = "invalid_jwt"
    INVALID_SESSION_COOKIE = "invalid_session_cookie"
    NO_SESSION_COOKIE_PROVIDED = "no_session_cookie_provided"
    MFA_CHALLENGE_REQUIRED = "mfa_challenge_required"
    MFA_ENROLLMENT_REQUIRED = "mfa_enrollment_required"
    SSO_REQUIRED = "sso_required"
    EMAIL_VERIFICATION_REQUIRED = "email_verification_required"
    ORGANIZATION_SELECTION_REQUIRED = "organization_selection_required"
    ORGANIZATION_AUTH_METHODS_REQUIRED = "organization_auth_methods_required"
    AUTHENTICATION_METHOD_NOT_ALLOWED = "authentication_method_not_allowed"
    RADAR_CHALLENGE_REQUIRED = "radar_challenge_required"
    REFRESH_DENIED = "refresh_denied"
    REFRESH_NETWORK_ERROR = "refresh_network_error"


def _map_refresh_exception_to_reason(
    exc: Exception,
) -> Union[AuthenticateWithSessionCookieFailureReason, str]:
    """Map an exception raised by a refresh request to a structured reason.

    Falls back to ``str(exc)`` for unknown errors so callers retain the
    pre-existing string form for diagnostics.
    """
    if isinstance(exc, MfaChallengeError):
        return AuthenticateWithSessionCookieFailureReason.MFA_CHALLENGE_REQUIRED
    if isinstance(exc, MfaEnrollmentError):
        return AuthenticateWithSessionCookieFailureReason.MFA_ENROLLMENT_REQUIRED
    if isinstance(exc, SsoRequiredError):
        return AuthenticateWithSessionCookieFailureReason.SSO_REQUIRED
    if isinstance(exc, EmailVerificationRequiredError):
        return AuthenticateWithSessionCookieFailureReason.EMAIL_VERIFICATION_REQUIRED
    if isinstance(exc, OrganizationSelectionRequiredError):
        return (
            AuthenticateWithSessionCookieFailureReason.ORGANIZATION_SELECTION_REQUIRED
        )
    if isinstance(exc, OrganizationAuthMethodsRequiredError):
        return AuthenticateWithSessionCookieFailureReason.ORGANIZATION_AUTH_METHODS_REQUIRED
    if isinstance(exc, AuthenticationMethodNotAllowedError):
        return (
            AuthenticateWithSessionCookieFailureReason.AUTHENTICATION_METHOD_NOT_ALLOWED
        )
    if isinstance(exc, RadarChallengeError):
        return AuthenticateWithSessionCookieFailureReason.RADAR_CHALLENGE_REQUIRED
    if isinstance(exc, AuthenticationError):
        return AuthenticateWithSessionCookieFailureReason.REFRESH_DENIED
    if isinstance(exc, (WorkOSConnectionError, WorkOSTimeoutError)):
        return AuthenticateWithSessionCookieFailureReason.REFRESH_NETWORK_ERROR
    return str(exc)


@dataclass(slots=True)
class AuthenticateWithSessionCookieSuccessResponse:
    """Successful session cookie authentication result."""

    authenticated: bool
    """Always True for successful authentication."""
    session_id: str
    """The authenticated session identifier."""
    organization_id: Optional[str] = None
    """The organization the user is authenticated into, if any."""
    role: Optional[str] = None
    """The user's primary role slug in the organization."""
    roles: Optional[Sequence[str]] = None
    """All role slugs assigned to the user."""
    permissions: Optional[Sequence[str]] = None
    """Permissions granted to the user."""
    user: Optional[Dict[str, Any]] = None
    """The authenticated user object."""
    impersonator: Optional[Dict[str, Any]] = None
    """Present when the session is impersonated; contains the impersonator's details."""
    entitlements: Optional[Sequence[str]] = None
    """Entitlements granted to the user."""
    feature_flags: Optional[Sequence[str]] = None
    """Feature flags enabled for the user."""


@dataclass(slots=True)
class AuthenticateWithSessionCookieErrorResponse:
    """Failed session cookie authentication result."""

    authenticated: bool
    """Always False for failed authentication."""
    reason: Union[AuthenticateWithSessionCookieFailureReason, str]
    """The reason authentication failed."""


@dataclass(slots=True)
class RefreshWithSessionCookieSuccessResponse:
    """Successful session cookie refresh result."""

    authenticated: bool
    """Always True for successful refresh."""
    sealed_session: str
    """The new sealed session token to set as a cookie."""
    session_id: str
    """The refreshed session identifier."""
    organization_id: Optional[str] = None
    """The organization the user is authenticated into, if any."""
    role: Optional[str] = None
    """The user's primary role slug in the organization."""
    roles: Optional[Sequence[str]] = None
    """All role slugs assigned to the user."""
    permissions: Optional[Sequence[str]] = None
    """Permissions granted to the user."""
    user: Optional[Dict[str, Any]] = None
    """The authenticated user object."""
    impersonator: Optional[Dict[str, Any]] = None
    """Present when the session is impersonated; contains the impersonator's details."""
    entitlements: Optional[Sequence[str]] = None
    """Entitlements granted to the user."""
    feature_flags: Optional[Sequence[str]] = None
    """Feature flags enabled for the user."""


@dataclass(slots=True)
class RefreshWithSessionCookieErrorResponse:
    """Failed session cookie refresh result."""

    authenticated: bool
    """Always False for failed refresh."""
    reason: Union[AuthenticateWithSessionCookieFailureReason, str]
    """The reason the refresh failed."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _JWKSKey(PyJWK):
    """A JWKS key that keeps its JWK.

    ``PyJWK`` has no public name for the JWK. The SDK reads the JWK to know
    if the key has an ``alg`` member.
    """

    def __init__(self, jwk: Dict[str, Any], algorithm: Optional[str] = None) -> None:
        super().__init__(jwk, algorithm)
        self.jwk = jwk


class _JWKSKeySet(PyJWKSet):
    """A key set that holds the keys that the SDK read.

    ``PyJWKSet`` reads each key again with no algorithm. Thus it cannot hold
    a key that PyJWT reads only for a given algorithm.
    """

    def __init__(self, keys: List[PyJWK]) -> None:
        self.keys = keys


def _key_for_algorithm(signing_key: PyJWK, algorithm: Optional[str]) -> Optional[PyJWK]:
    """The JWKS key as a key for the signature algorithm of a token, or None.

    The SDK has no list of algorithms. The JWKS key decides the algorithm,
    and PyJWT makes each decision:

    - PyJWT gives one algorithm to a key when it reads the key. It uses the
      ``alg`` member of the key. If the key has no ``alg`` member, it uses
      the type and the curve of the key. ``_read_jwk`` gives the rule for a
      key that gets no algorithm in that way.
    - If the key has an ``alg`` member, ``algorithm`` must be equal to it.
    - If the key has no ``alg`` member, PyJWT reads the key again for
      ``algorithm``. PyJWT refuses an algorithm that is not for the type of
      the key.
    - PyJWT refuses a key that is not on the curve of its algorithm.

    A key from a replacement for ``Session.jwks`` is a ``PyJWK``. It does
    not show if its JWK has an ``alg`` member. Thus ``algorithm`` must be
    equal to the algorithm that PyJWT gave to that key.

    The key must be a public key. A symmetric key and a private key are not
    keys for an access token. If the key has a ``use`` member, that member
    must be ``sig``.

    Returns:
        The key, or None if the key is not a key for ``algorithm``.
    """
    try:
        if (
            signing_key.algorithm_name != algorithm
            and isinstance(signing_key, _JWKSKey)
            and "alg" not in signing_key.jwk
        ):
            # ``PyJWK`` does not compare a given algorithm with the ``alg``
            # member of the key. Thus the SDK gives an algorithm only for a
            # key that has no ``alg`` member.
            signing_key = PyJWK(signing_key.jwk, algorithm)
        # ``jwt.decode`` makes this check again, but its error for a key of
        # an incorrect type or curve is not an ``InvalidTokenError``.
        key = signing_key.Algorithm.prepare_key(signing_key.key)
    except Exception:
        # PyJWT does not accept the algorithm for the key. The error can
        # have a type that PyJWT does not document.
        return None
    if (
        signing_key.algorithm_name == algorithm
        and isinstance(key, PublicKeyTypes)
        and signing_key.public_key_use in (None, "sig")
    ):
        return signing_key
    return None


def _match_key(
    signing_keys: Sequence[PyJWK], kid: Optional[str], algorithm: Optional[str]
) -> Optional[PyJWK]:
    """The first key that has ``kid`` and is a key for ``algorithm``."""
    for signing_key in signing_keys:
        if signing_key.key_id == kid:
            key = _key_for_algorithm(signing_key, algorithm)
            if key is not None:
                return key
    return None


def _read_jwk(jwk: Dict[str, Any]) -> Optional[PyJWK]:
    """Read one key of a JWKS, or give None if PyJWT cannot read the key.

    PyJWT gets the algorithm of a key from its ``alg`` member. If the key
    has no ``alg`` member, PyJWT gets the algorithm from the type and the
    curve of the key. For some keys, PyJWT gets no algorithm in that way.
    An algorithm of PyJWT can read some of these keys.

    Thus the SDK asks each algorithm of PyJWT to read a key that has no
    ``alg`` member. The first algorithm that reads the key becomes the
    algorithm of the key. ``_key_for_algorithm`` reads the key again for a
    token that has a different algorithm.
    """
    try:
        return _JWKSKey(jwk)
    except Exception:
        # PyJWT cannot read the key. The error can have a type that PyJWT
        # does not document. For example, PyJWT raises TypeError for a key
        # whose ``alg`` member is a list and KeyError for an ``oct`` key
        # without ``k``.
        if "alg" in jwk:
            # The ``alg`` member decides the algorithm. The SDK does not
            # read the key for a different algorithm.
            return None
    for name in get_default_algorithms():
        try:
            return _JWKSKey(jwk, name)
        except Exception:
            continue
    return None


def _read_jwk_set(document: Any) -> PyJWKSet:
    """Read a JWKS document one key at a time.

    ``PyJWKSet`` reads the document as one unit. A key that PyJWT cannot
    read, for example a key whose ``alg`` member is a list, makes the whole
    document unusable. This function ignores such a key and keeps the other
    keys.

    Raises:
        jwt.exceptions.PyJWKSetError: The document is not a JWKS, or PyJWT
            can read none of its keys.
    """
    if not isinstance(document, dict):
        raise jwt.exceptions.PyJWKSetError("The JWKS document is not a JSON object")
    members = cast(Dict[str, Any], document).get("keys")
    if not isinstance(members, list):
        raise jwt.exceptions.PyJWKSetError("The JWKS document has no keys array")

    keys: List[PyJWK] = []
    for member in cast(List[Any], members):
        if not isinstance(member, dict):
            continue
        key = _read_jwk(cast(Dict[str, Any], member))
        if key is not None:
            keys.append(key)
    if not keys:
        raise jwt.exceptions.PyJWKSetError("PyJWT can read no key of the JWKS")
    return _JWKSKeySet(keys)


class _JWKSClient(PyJWKClient):
    """A ``PyJWKClient`` that reads the JWKS one key at a time and selects
    a key by its ``kid`` and the algorithm of the token.

    ``PyJWKClient`` reads the JWKS as one document. A key that PyJWT cannot
    read makes the whole document unusable, and no token verifies. It also
    selects a key by its ``kid`` only. When an RSA key and an EC key have
    the same ``kid``, only the first key in the JWKS verifies tokens.

    The client keeps the keys for ``lifespan`` seconds. For a token whose
    key is not in the JWKS, it gets the JWKS again, one time at most in
    each ``cooldown_duration`` seconds.
    """

    def __init__(self, uri: str, lifespan: float = 300, **options: Any) -> None:
        # The JWKS cache of PyJWKClient reads the document as one unit, thus
        # the client keeps the keys that it read in a cache of its own.
        super().__init__(uri, cache_jwk_set=False, **options)
        self._lifespan = lifespan
        self._jwk_set: Optional[PyJWKSet] = None
        self._fetched_at: Optional[float] = None
        self._lock = threading.RLock()

    def get_jwk_set(self, refresh: bool = False) -> PyJWKSet:
        """The keys of the JWKS.

        The client gets the JWKS again if ``refresh`` is true, or if the
        keys are ``lifespan`` seconds old or older.
        """
        with self._lock:
            if refresh or self._jwk_set is None or self._age() >= self._lifespan:
                self._jwk_set = _read_jwk_set(self.fetch_data())
                self._fetched_at = time.monotonic()
            return self._jwk_set

    def get_signing_key_from_jwt(self, token: Union[str, bytes]) -> PyJWK:
        """The key that has the ``kid`` of the token and is a key for the
        algorithm of the token."""
        header = jwt.get_unverified_header(token)
        return self.get_signing_key_for_algorithm(header.get("kid"), header.get("alg"))

    def get_signing_key_for_algorithm(
        self, kid: Optional[str], algorithm: Optional[str]
    ) -> PyJWK:
        """The first key that has ``kid`` and is a key for ``algorithm``.

        Raises:
            jwt.exceptions.PyJWKClientError: The JWKS has no such key, also
                after the client got the JWKS again.
        """
        with self._lock:
            signing_key = _match_key(self.get_signing_keys(), kid, algorithm)
            if signing_key is None and self._age() >= self.cooldown_duration:
                signing_keys = self.get_signing_keys(refresh=True)
                signing_key = _match_key(signing_keys, kid, algorithm)
            if signing_key is None:
                raise jwt.exceptions.PyJWKClientError(
                    f'Unable to find a signing key that matches: "{kid}"'
                )
            return signing_key

    def _age(self) -> float:
        """Seconds since the client got the JWKS. Infinite before the first time."""
        if self._fetched_at is None:
            return math.inf
        return time.monotonic() - self._fetched_at


@lru_cache(maxsize=None)
def _get_jwks_client(jwks_url: str) -> _JWKSClient:
    user_agent = f"WorkOS Python/{platform.python_version()} Python SDK/{_SDK_VERSION}"
    return _JWKSClient(jwks_url, headers={"User-Agent": user_agent})


def _get_signing_key(jwks: PyJWKClient, token: str) -> PyJWK:
    """Find the JWKS key that verifies the signature of an access token.

    The key decides the algorithm of the token. ``_key_for_algorithm`` gives
    the rules. The SDK makes these checks before it gives the key to PyJWT.

    Raises:
        jwt.exceptions.InvalidTokenError: One of these conditions is true:

            - PyJWT cannot read the token.
            - PyJWT has no public key algorithm with the name in the token.
            - The token has a ``crit`` header.
            - No usable JWKS key has the ``kid`` of the token.
            - PyJWT can read no key of the JWKS.
            - The key is not a key for the algorithm of the token.
        jwt.exceptions.PyJWKClientConnectionError: The JWKS request failed.
        OSError: The connection stopped in the body of the JWKS response.
    """
    try:
        header = jwt.get_unverified_header(token)
    except jwt.exceptions.InvalidTokenError:
        raise
    except Exception as error:
        # PyJWT cannot read the token. For example, PyJWT raises
        # UnicodeEncodeError for a token that has a lone surrogate.
        raise jwt.exceptions.InvalidTokenError("PyJWT cannot read the token") from error
    algorithm = header.get("alg")
    signature_algorithm = (
        get_default_algorithms().get(algorithm) if isinstance(algorithm, str) else None
    )
    if signature_algorithm is None or isinstance(
        signature_algorithm, (HMACAlgorithm, NoneAlgorithm)
    ):
        # PyJWT does not know the algorithm, or the algorithm is a MAC or
        # gives no signature. No JWKS key can verify the token, thus the SDK
        # makes no JWKS request.
        raise jwt.exceptions.InvalidAlgorithmError(
            "PyJWT has no public key algorithm with the name in the token"
        )
    if "crit" in header:
        # RFC 7515, section 4.1.11: the SDK must understand each extension
        # that the "crit" header names. The SDK understands no extension.
        raise jwt.exceptions.InvalidTokenError(
            'The token has a "crit" header, which the SDK does not accept'
        )

    try:
        signing_key = jwks.get_signing_key_from_jwt(token)
    except (jwt.exceptions.PyJWKClientConnectionError, OSError):
        # The JWKS request failed. This is not a defect of the token, thus
        # the callers keep their usual result for this error. PyJWT raises
        # OSError when the connection stops in the body of the response.
        raise
    except Exception as error:
        # The JWKS has no key for the token, or PyJWT can read no key of the
        # JWKS. A replacement for ``Session.jwks`` can raise an error of a
        # type that PyJWT does not document.
        raise jwt.exceptions.InvalidTokenError(
            "The JWKS has no usable key for the key ID of the token"
        ) from error

    # ``_JWKSClient`` selects a key for the algorithm of the token. A
    # replacement for ``Session.jwks`` can select a key by its ``kid`` only.
    key = _key_for_algorithm(signing_key, algorithm)
    if key is None:
        raise jwt.exceptions.InvalidAlgorithmError(
            "The algorithm of the token does not agree with its JWKS key"
        )
    return key


def _decode(token: str, signing_key: PyJWK, **arguments: Any) -> Dict[str, Any]:
    """Verify an access token with PyJWT, and give the claims of the token.

    PyJWT gives an ``InvalidTokenError`` for a signature that is not
    correct. The signature check can also raise an error of a different
    type. For example, ``cryptography`` raises ``ValueError`` for an RSA key
    that is too small for the hash of the algorithm. PyJWT cannot verify the
    token then. Thus this function changes each error of a different type to
    an ``InvalidTokenError``.

    Raises:
        jwt.exceptions.InvalidTokenError: PyJWT cannot verify the token.
    """
    try:
        return jwt.decode(token, signing_key, **arguments)
    except jwt.exceptions.InvalidTokenError:
        raise
    except Exception as error:
        raise jwt.exceptions.InvalidTokenError(
            "PyJWT cannot verify the token"
        ) from error


def seal_data(data: Dict[str, Any], key: str) -> str:
    """Encrypt a dictionary with Fernet symmetric encryption."""
    fernet = Fernet(key)
    encrypted_bytes = fernet.encrypt(json.dumps(data).encode())
    return encrypted_bytes.decode("utf-8")


def unseal_data(sealed_data: str, key: str) -> Dict[str, Any]:
    """Decrypt a Fernet-encrypted string back to a dictionary."""
    fernet = Fernet(key)
    encrypted_bytes = sealed_data.encode("utf-8")
    decrypted_str = fernet.decrypt(encrypted_bytes).decode()
    return cast(Dict[str, Any], json.loads(decrypted_str))


def seal_session_from_auth_response(
    *,
    access_token: str,
    refresh_token: str,
    user: Dict[str, Any],
    impersonator: Optional[Dict[str, Any]] = None,
    cookie_password: str,
) -> str:
    """Seal session data from an authentication response into a cookie-safe string.

    Args:
        access_token: The access token from the auth response.
        refresh_token: The refresh token from the auth response.
        user: The user dict from the auth response.
        impersonator: The impersonator dict, if present.
        cookie_password: The Fernet key used to seal the session.

    Returns:
        A sealed session string suitable for storing in a cookie.
    """
    session_data: Dict[str, Any] = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "user": user,
    }
    if impersonator is not None:
        session_data["impersonator"] = impersonator
    return seal_data(session_data, cookie_password)


def _is_user_access_token(claims: Dict[str, Any]) -> bool:
    """Whether verified claims belong to a user session access token.

    Other token types signed by the same environment key (agent and widget
    tokens) must not authenticate a session cookie.
    """
    return (
        isinstance(claims.get("sid"), str)
        and isinstance(claims.get("auth_time"), (int, float))
        and claims.get("sub_profile") in (None, "user")
        and claims.get("sub_type") is None
    )


def _has_numeric_exp(claims: Dict[str, Any]) -> bool:
    """Whether the ``exp`` claim of verified claims is a JSON number.

    PyJWT reads the ``exp`` claim with ``int()``. Thus PyJWT accepts an ``exp``
    claim that is a string of digits.
    """
    exp = claims.get("exp")
    # A JSON boolean is not a number, but ``bool`` is a subclass of ``int``.
    return isinstance(exp, (int, float)) and not isinstance(exp, bool)


# ---------------------------------------------------------------------------
# Session (sync)
# ---------------------------------------------------------------------------


class Session:
    """Server-side session management using sealed cookies and JWT validation.

    The key for the signature of the access token comes from the JWKS of the
    environment. That key decides the signature algorithm. The SDK has no
    list of algorithms.
    """

    def __init__(
        self,
        *,
        client: "WorkOSClient",
        session_data: str,
        cookie_password: str,
    ) -> None:
        if not cookie_password:
            raise ValueError("cookie_password is required")

        self._client = client
        self.session_data = session_data
        self.cookie_password = cookie_password

        jwks_url = f"{client.base_url}sso/jwks/{client.client_id}"
        self.jwks: PyJWKClient = _get_jwks_client(jwks_url)

    def authenticate(
        self,
    ) -> Union[
        AuthenticateWithSessionCookieSuccessResponse,
        AuthenticateWithSessionCookieErrorResponse,
    ]:
        """Validate the sealed session cookie and return the session claims.

        Raises:
            jwt.exceptions.PyJWKClientConnectionError: The JWKS request failed.
            OSError: The connection stopped in the body of the JWKS response.
        """
        if not self.session_data:
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.NO_SESSION_COOKIE_PROVIDED,
            )

        try:
            session = unseal_data(self.session_data, self.cookie_password)
        except Exception:
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE,
            )

        if not session.get("access_token"):
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE,
            )

        try:
            signing_key = _get_signing_key(self.jwks, session["access_token"])
            decoded = _decode(
                session["access_token"],
                signing_key,
                options={"verify_aud": False, "require": ["exp"]},
                leeway=self._client._jwt_leeway,
                issuer=self._client._jwt_issuer,
            )
        except jwt.exceptions.InvalidTokenError:
            # ``_get_signing_key`` gives this error for a JWKS that has no
            # usable key. Do not catch ``PyJWKClientError`` here: a JWKS
            # request failure is not a defect of the token.
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_JWT,
            )

        if not _is_user_access_token(decoded) or not _has_numeric_exp(decoded):
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_JWT,
            )

        return AuthenticateWithSessionCookieSuccessResponse(
            authenticated=True,
            session_id=decoded["sid"],
            organization_id=decoded.get("org_id"),
            role=decoded.get("role"),
            roles=decoded.get("roles"),
            permissions=decoded.get("permissions"),
            entitlements=decoded.get("entitlements"),
            user=session.get("user"),
            impersonator=session.get("impersonator"),
            feature_flags=decoded.get("feature_flags"),
        )

    def refresh(
        self,
        *,
        organization_id: Optional[str] = None,
        cookie_password: Optional[str] = None,
    ) -> Union[
        RefreshWithSessionCookieSuccessResponse,
        RefreshWithSessionCookieErrorResponse,
    ]:
        """Refresh the session using the stored refresh token.

        Raises:
            ConfigurationError: The client authenticates with workload identity
                credentials. The refresh request sends the API key as the
                client secret, and that client has none.
        """
        # Read first, and outside the ``try`` below, so that a client with no
        # API key to send is an error and not a failed refresh.
        client_secret = self._client._client_secret("refresh")
        effective_cookie_password = cookie_password or self.cookie_password

        try:
            session = unseal_data(self.session_data, effective_cookie_password)
        except Exception:
            return RefreshWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE,
            )

        if not session.get("refresh_token") or not session.get("user"):
            return RefreshWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE,
            )

        try:
            body: Dict[str, Any] = {
                "grant_type": "refresh_token",
                "client_id": self._client.client_id,
                "client_secret": client_secret,
                "refresh_token": session["refresh_token"],
            }
            if organization_id is not None:
                body["organization_id"] = organization_id

            auth_response = self._client.request_raw(
                method="post",
                path=("user_management", "authenticate"),
                body=body,
            )

            access_token = auth_response.get("access_token")
            refresh_token = auth_response.get("refresh_token")
            if not access_token or not refresh_token:
                return RefreshWithSessionCookieErrorResponse(
                    authenticated=False,
                    reason=AuthenticateWithSessionCookieFailureReason.REFRESH_DENIED,
                )

            user = auth_response.get("user") or {}
            impersonator = auth_response.get("impersonator")

            try:
                signing_key = _get_signing_key(self.jwks, access_token)
                decoded = _decode(
                    access_token,
                    signing_key,
                    options={"verify_aud": False, "require": ["exp"]},
                    leeway=self._client._jwt_leeway,
                    issuer=self._client._jwt_issuer,
                )
            except (
                jwt.exceptions.InvalidTokenError,
                jwt.exceptions.PyJWKClientError,
            ):
                return RefreshWithSessionCookieErrorResponse(
                    authenticated=False,
                    reason=AuthenticateWithSessionCookieFailureReason.INVALID_JWT,
                )

            session_id = decoded.get("sid")
            if not session_id or not _has_numeric_exp(decoded):
                return RefreshWithSessionCookieErrorResponse(
                    authenticated=False,
                    reason=AuthenticateWithSessionCookieFailureReason.INVALID_JWT,
                )

            new_sealed = seal_session_from_auth_response(
                access_token=access_token,
                refresh_token=refresh_token,
                user=user,
                impersonator=impersonator,
                cookie_password=effective_cookie_password,
            )

            self.session_data = new_sealed
            self.cookie_password = effective_cookie_password

            return RefreshWithSessionCookieSuccessResponse(
                authenticated=True,
                sealed_session=new_sealed,
                session_id=session_id,
                organization_id=decoded.get("org_id"),
                role=decoded.get("role"),
                roles=decoded.get("roles"),
                permissions=decoded.get("permissions"),
                entitlements=decoded.get("entitlements"),
                user=user,
                impersonator=impersonator,
                feature_flags=decoded.get("feature_flags"),
            )
        except Exception as e:
            return RefreshWithSessionCookieErrorResponse(
                authenticated=False, reason=_map_refresh_exception_to_reason(e)
            )

    def get_logout_url(self, return_to: Optional[str] = None) -> str:
        """Get the logout URL for the current session."""
        auth_response = self.authenticate()

        if isinstance(auth_response, AuthenticateWithSessionCookieErrorResponse):
            raise ValueError(
                f"Failed to extract session ID for logout URL: {auth_response.reason}"
            )

        return self._client.user_management.get_logout_url(
            session_id=auth_response.session_id,
            return_to=return_to,
        )


# ---------------------------------------------------------------------------
# AsyncSession
# ---------------------------------------------------------------------------


class AsyncSession:
    """Async server-side session management using sealed cookies and JWT validation.

    The key for the signature of the access token comes from the JWKS of the
    environment. That key decides the signature algorithm. The SDK has no
    list of algorithms.
    """

    def __init__(
        self,
        *,
        client: "AsyncWorkOSClient",
        session_data: str,
        cookie_password: str,
    ) -> None:
        if not cookie_password:
            raise ValueError("cookie_password is required")

        self._client = client
        self.session_data = session_data
        self.cookie_password = cookie_password

        jwks_url = f"{client.base_url}sso/jwks/{client.client_id}"
        self.jwks: PyJWKClient = _get_jwks_client(jwks_url)

    def authenticate(
        self,
    ) -> Union[
        AuthenticateWithSessionCookieSuccessResponse,
        AuthenticateWithSessionCookieErrorResponse,
    ]:
        """Validate the sealed session cookie and return the session claims.

        Note: This method is synchronous because it only performs local
        operations (Fernet decryption and JWT validation using cached JWKS).

        Raises:
            jwt.exceptions.PyJWKClientConnectionError: The JWKS request failed.
            OSError: The connection stopped in the body of the JWKS response.
        """
        if not self.session_data:
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.NO_SESSION_COOKIE_PROVIDED,
            )

        try:
            session = unseal_data(self.session_data, self.cookie_password)
        except Exception:
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE,
            )

        if not session.get("access_token"):
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE,
            )

        try:
            signing_key = _get_signing_key(self.jwks, session["access_token"])
            decoded = _decode(
                session["access_token"],
                signing_key,
                options={"verify_aud": False, "require": ["exp"]},
                leeway=self._client._jwt_leeway,
                issuer=self._client._jwt_issuer,
            )
        except jwt.exceptions.InvalidTokenError:
            # ``_get_signing_key`` gives this error for a JWKS that has no
            # usable key. Do not catch ``PyJWKClientError`` here: a JWKS
            # request failure is not a defect of the token.
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_JWT,
            )

        if not _is_user_access_token(decoded) or not _has_numeric_exp(decoded):
            return AuthenticateWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_JWT,
            )

        return AuthenticateWithSessionCookieSuccessResponse(
            authenticated=True,
            session_id=decoded["sid"],
            organization_id=decoded.get("org_id"),
            role=decoded.get("role"),
            roles=decoded.get("roles"),
            permissions=decoded.get("permissions"),
            entitlements=decoded.get("entitlements"),
            user=session.get("user"),
            impersonator=session.get("impersonator"),
            feature_flags=decoded.get("feature_flags"),
        )

    async def refresh(
        self,
        *,
        organization_id: Optional[str] = None,
        cookie_password: Optional[str] = None,
    ) -> Union[
        RefreshWithSessionCookieSuccessResponse,
        RefreshWithSessionCookieErrorResponse,
    ]:
        """Refresh the session using the stored refresh token.

        Raises:
            ConfigurationError: The client authenticates with workload identity
                credentials. The refresh request sends the API key as the
                client secret, and that client has none.
        """
        # Read first, and outside the ``try`` below, so that a client with no
        # API key to send is an error and not a failed refresh.
        client_secret = self._client._client_secret("refresh")
        effective_cookie_password = cookie_password or self.cookie_password

        try:
            session = unseal_data(self.session_data, effective_cookie_password)
        except Exception:
            return RefreshWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE,
            )

        if not session.get("refresh_token") or not session.get("user"):
            return RefreshWithSessionCookieErrorResponse(
                authenticated=False,
                reason=AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE,
            )

        try:
            body: Dict[str, Any] = {
                "grant_type": "refresh_token",
                "client_id": self._client.client_id,
                "client_secret": client_secret,
                "refresh_token": session["refresh_token"],
            }
            if organization_id is not None:
                body["organization_id"] = organization_id

            auth_response = await self._client.request_raw(
                method="post",
                path=("user_management", "authenticate"),
                body=body,
            )

            access_token = auth_response.get("access_token")
            refresh_token = auth_response.get("refresh_token")
            if not access_token or not refresh_token:
                return RefreshWithSessionCookieErrorResponse(
                    authenticated=False,
                    reason=AuthenticateWithSessionCookieFailureReason.REFRESH_DENIED,
                )

            user = auth_response.get("user") or {}
            impersonator = auth_response.get("impersonator")

            try:
                # The JWKS client can make a synchronous HTTP request. Do the
                # lookup in a worker thread, so that the event loop continues.
                signing_key = await asyncio.to_thread(
                    _get_signing_key, self.jwks, access_token
                )
                decoded = _decode(
                    access_token,
                    signing_key,
                    options={"verify_aud": False, "require": ["exp"]},
                    leeway=self._client._jwt_leeway,
                    issuer=self._client._jwt_issuer,
                )
            except (
                jwt.exceptions.InvalidTokenError,
                jwt.exceptions.PyJWKClientError,
            ):
                return RefreshWithSessionCookieErrorResponse(
                    authenticated=False,
                    reason=AuthenticateWithSessionCookieFailureReason.INVALID_JWT,
                )

            session_id = decoded.get("sid")
            if not session_id or not _has_numeric_exp(decoded):
                return RefreshWithSessionCookieErrorResponse(
                    authenticated=False,
                    reason=AuthenticateWithSessionCookieFailureReason.INVALID_JWT,
                )

            new_sealed = seal_session_from_auth_response(
                access_token=access_token,
                refresh_token=refresh_token,
                user=user,
                impersonator=impersonator,
                cookie_password=effective_cookie_password,
            )

            self.session_data = new_sealed
            self.cookie_password = effective_cookie_password

            return RefreshWithSessionCookieSuccessResponse(
                authenticated=True,
                sealed_session=new_sealed,
                session_id=session_id,
                organization_id=decoded.get("org_id"),
                role=decoded.get("role"),
                roles=decoded.get("roles"),
                permissions=decoded.get("permissions"),
                entitlements=decoded.get("entitlements"),
                user=user,
                impersonator=impersonator,
                feature_flags=decoded.get("feature_flags"),
            )
        except Exception as e:
            return RefreshWithSessionCookieErrorResponse(
                authenticated=False, reason=_map_refresh_exception_to_reason(e)
            )

    async def get_logout_url(self, return_to: Optional[str] = None) -> str:
        """Get the logout URL for the current session."""
        # ``authenticate`` can make a synchronous JWKS request. Call it in a
        # worker thread, so that the event loop continues.
        auth_response = await asyncio.to_thread(self.authenticate)

        if isinstance(auth_response, AuthenticateWithSessionCookieErrorResponse):
            raise ValueError(
                f"Failed to extract session ID for logout URL: {auth_response.reason}"
            )

        return self._client.user_management.get_logout_url(
            session_id=auth_response.session_id,
            return_to=return_to,
        )
