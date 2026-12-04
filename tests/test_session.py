import base64
import datetime
import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, MagicMock

import jwt as pyjwt
import pytest
from cryptography import x509
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID

import workos.session as session_module
from workos import AsyncWorkOSClient, WorkOSClient
from workos._errors import (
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
from workos.session import (
    AsyncSession,
    AuthenticateWithSessionCookieErrorResponse,
    AuthenticateWithSessionCookieFailureReason,
    AuthenticateWithSessionCookieSuccessResponse,
    RefreshWithSessionCookieErrorResponse,
    RefreshWithSessionCookieSuccessResponse,
    Session,
    _map_refresh_exception_to_reason,
    seal_data,
    seal_session_from_auth_response,
    unseal_data,
)


def _generate_rsa_key_pair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    return private_key, public_key


def _jwt_payload(claims=None, expired=False):
    now = time.time()
    payload = {
        "sid": "session_01",
        "org_id": "org_01",
        "role": "admin",
        "roles": ["admin"],
        "permissions": ["read", "write"],
        "entitlements": ["premium"],
        "feature_flags": ["beta"],
        "iat": int(now),
        "auth_time": int(now),
        "exp": int(now - 300) if expired else int(now + 3600),
    }
    if claims:
        payload.update(claims)
    return payload


def _make_jwt(private_key, claims=None, expired=False):
    return pyjwt.encode(_jwt_payload(claims, expired), private_key, algorithm="RS256")


COOKIE_PASSWORD = Fernet.generate_key().decode("utf-8")


# ---------------------------------------------------------------------------
# JWKS and token helpers
#
# The helpers make each JWK and each signature without PyJWT, so that the
# tests do not use the library under test to make their inputs. All keys are
# made for one test run.
# ---------------------------------------------------------------------------


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_uint(value, size=None):
    if size is None:
        size = (value.bit_length() + 7) // 8
    return _b64url(value.to_bytes(size, "big"))


def _rsa_jwk(public_key, kid, **members):
    numbers = public_key.public_numbers()
    return {
        "kty": "RSA",
        "kid": kid,
        "use": "sig",
        "alg": "RS256",
        "n": _b64url_uint(numbers.n),
        "e": _b64url_uint(numbers.e),
        **members,
    }


def _ec_jwk(public_key, kid, **members):
    numbers = public_key.public_numbers()
    size = (public_key.curve.key_size + 7) // 8
    crv, alg = {"secp256r1": ("P-256", "ES256"), "secp384r1": ("P-384", "ES384")}[
        public_key.curve.name
    ]
    return {
        "kty": "EC",
        "kid": kid,
        "use": "sig",
        "alg": alg,
        "crv": crv,
        "x": _b64url_uint(numbers.x, size),
        "y": _b64url_uint(numbers.y, size),
        **members,
    }


def _certificate_members(private_key):
    """The ``x5c`` and ``x5t#S256`` members for a self-signed certificate."""
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "workos-python tests")])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(private_key, hashes.SHA256())
    )
    der = certificate.public_bytes(serialization.Encoding.DER)
    return {
        "x5c": [base64.b64encode(der).decode("ascii")],
        "x5t#S256": _b64url(hashlib.sha256(der).digest()),
    }


def _without(jwk, *members):
    return {name: value for name, value in jwk.items() if name not in members}


def _signing_key(public_key):
    """A ``PyJWK`` for an RSA public key, as ``PyJWKClient`` returns it."""
    return pyjwt.PyJWK(_rsa_jwk(public_key, "test-key"))


def _public_pem(private_key):
    return private_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def _rsa_signature(private_key, signing_input, hash_algorithm=None):
    return private_key.sign(
        signing_input, padding.PKCS1v15(), hash_algorithm or hashes.SHA256()
    )


def _rsa_pss_signature(private_key, signing_input):
    pss = padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32)
    return private_key.sign(signing_input, pss, hashes.SHA256())


def _ecdsa_der_signature(private_key, signing_input, hash_algorithm=None):
    return private_key.sign(signing_input, ec.ECDSA(hash_algorithm or hashes.SHA256()))


def _ecdsa_signature(private_key, signing_input, hash_algorithm=None):
    """The JWS form of an ECDSA signature: r || s, each of the curve size."""
    r, s = decode_dss_signature(
        _ecdsa_der_signature(private_key, signing_input, hash_algorithm)
    )
    size = (private_key.curve.key_size + 7) // 8
    return r.to_bytes(size, "big") + s.to_bytes(size, "big")


def _compact_jws(header, sign, claims=None):
    """Make a compact JWS by hand, so that a test controls each part."""
    signing_input = ".".join(
        _b64url(json.dumps(part, separators=(",", ":")).encode("utf-8"))
        for part in ({"typ": "JWT", **header}, _jwt_payload(claims))
    )
    return f"{signing_input}.{_b64url(sign(signing_input.encode('ascii')))}"


def _with_signature(token, change):
    """Replace the signature of a compact JWS with ``change(signature)``."""
    signing_input, signature = token.rsplit(".", 1)
    raw = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    return f"{signing_input}.{_b64url(change(raw))}"


def _flip_last_bit(signature):
    return signature[:-1] + bytes([signature[-1] ^ 0x01])


class _FixedJWKSResponse(pyjwt.PyJWKClient):
    """Replaces the HTTP request of a ``PyJWKClient`` with a fixed result."""

    def __init__(self, keys=(), document=None, error=None, **options):
        super().__init__("https://api.workos.test/sso/jwks/client_test_123", **options)
        self.keys = list(keys)
        self.document = document
        self.error = error
        self.fetch_count = 0

    def fetch_data(self):
        self.fetch_count += 1
        if self.error is not None:
            raise self.error
        if self.document is not None:
            return self.document
        return {"keys": list(self.keys)}


class _StaticJWKSClient(_FixedJWKSResponse, session_module._JWKSClient):
    """The JWKS client of the SDK, with a fixed result for its HTTP request.

    Only the HTTP request is replaced. The client reads the document, selects
    the key and keeps its cache as it does for a document from the network.
    """


class _PlainJWKSClient(_FixedJWKSResponse):
    """A ``PyJWKClient`` that is not the client of the SDK.

    Code that replaces ``session.jwks`` can give such a client. It reads the
    document as one unit and selects a key by its kid only.
    """


class _Clock:
    """Replaces ``time.monotonic`` with a clock that the test moves."""

    def __init__(self, monkeypatch):
        self.now = 1000.0
        monkeypatch.setattr(session_module.time, "monotonic", lambda: self.now)

    def advance(self, seconds):
        self.now += seconds


class _SigningKeys:
    """Key pairs for one test run and the JWKS members that publish them."""

    def __init__(self):
        self.rsa_private = rsa.generate_private_key(
            public_exponent=65537, key_size=2048
        )
        self.other_rsa_private = rsa.generate_private_key(
            public_exponent=65537, key_size=2048
        )
        self.ec_private = ec.generate_private_key(ec.SECP256R1())
        self.other_ec_private = ec.generate_private_key(ec.SECP256R1())
        self.p384_private = ec.generate_private_key(ec.SECP384R1())
        self.okp_private = ed25519.Ed25519PrivateKey.generate()

        # The RSA member has the same members as a key from the WorkOS API.
        self.rsa_jwk = _rsa_jwk(
            self.rsa_private.public_key(),
            "rsa-1",
            **_certificate_members(self.rsa_private),
        )
        self.ec_jwk = _ec_jwk(self.ec_private.public_key(), "ec-1")
        self.p384_jwk = _ec_jwk(self.p384_private.public_key(), "p384-1")

        # Keys of types that the SDK cannot use. They must have no effect.
        self.okp_jwk = {
            "kty": "OKP",
            "kid": "okp-1",
            "use": "sig",
            "alg": "EdDSA",
            "crv": "Ed25519",
            "x": _b64url(
                self.okp_private.public_key().public_bytes(
                    serialization.Encoding.Raw, serialization.PublicFormat.Raw
                )
            ),
        }
        self.akp_jwk = {
            "kty": "AKP",
            "kid": "akp-1",
            "use": "sig",
            "alg": "ML-DSA-44",
            "pub": _b64url(bytes(1312)),
        }
        self.unknown_kty_jwk = {
            "kty": "FUTURE",
            "kid": "future-1",
            "use": "sig",
            "alg": "FUTURE-1",
            "material": {"nested": [1, 2, 3]},
        }

    def malformed_members(self):
        """JWKS members that are not keys, or keys with a defect."""
        return [
            "not-a-key",
            7,
            None,
            [],
            {},
            {"kid": "no-kty"},
            {"kty": "RSA", "kid": "rsa-no-modulus", "e": "AQAB"},
            {"kty": "RSA", "kid": "rsa-number-modulus", "n": 12345, "e": "AQAB"},
            _without({**self.ec_jwk, "kid": "ec-no-point"}, "x", "y"),
            {**self.ec_jwk, "kid": "ec-number-point", "x": 5},
            {**self.ec_jwk, "kid": "ec-short-point", "x": _b64url(bytes(31))},
            {
                **self.ec_jwk,
                "kid": "ec-off-curve",
                "x": _b64url_uint(1, 32),
                "y": _b64url_uint(1, 32),
            },
        ]

    def sign_rs256(self, data):
        return _rsa_signature(self.rsa_private, data)

    def sign_es256(self, data):
        return _ecdsa_signature(self.ec_private, data)

    def rs256_token(self, kid="rsa-1", claims=None):
        return _compact_jws({"alg": "RS256", "kid": kid}, self.sign_rs256, claims)

    def es256_token(self, kid="ec-1", claims=None):
        return _compact_jws({"alg": "ES256", "kid": kid}, self.sign_es256, claims)


def _valid_token_cases(keys):
    """Map each case to ``(JWKS members, token)``. Each token must verify."""
    rsa_jwk, ec_jwk = keys.rsa_jwk, keys.ec_jwk
    future_keys = [keys.okp_jwk, keys.akp_jwk, keys.unknown_kty_jwk]
    rs256, es256 = keys.rs256_token(), keys.es256_token()
    shared_rsa_jwk, shared_ec_jwk = (
        {**rsa_jwk, "kid": "shared"},
        {**ec_jwk, "kid": "shared"},
    )
    shared_rs256 = keys.rs256_token(kid="shared")
    shared_es256 = keys.es256_token(kid="shared")
    return {
        "rs256": ([rsa_jwk], rs256),
        "es256": ([ec_jwk], es256),
        "rs256_rsa_then_ec": ([rsa_jwk, ec_jwk], rs256),
        "rs256_ec_then_rsa": ([ec_jwk, rsa_jwk], rs256),
        "es256_rsa_then_ec": ([rsa_jwk, ec_jwk], es256),
        "es256_ec_then_rsa": ([ec_jwk, rsa_jwk], es256),
        "rs256_with_okp_akp_and_unknown_kty": (
            [*future_keys, rsa_jwk, ec_jwk],
            rs256,
        ),
        "es256_with_okp_akp_and_unknown_kty": (
            [rsa_jwk, ec_jwk, *future_keys],
            es256,
        ),
        "rs256_with_p384_key": ([keys.p384_jwk, rsa_jwk], rs256),
        "es256_with_p384_key": ([keys.p384_jwk, ec_jwk], es256),
        "rs256_with_malformed_members": (
            [*keys.malformed_members(), rsa_jwk, ec_jwk],
            rs256,
        ),
        "es256_with_malformed_members": (
            [rsa_jwk, ec_jwk, *keys.malformed_members()],
            es256,
        ),
        "rs256_key_without_x5c_and_x5t": (
            [_without(rsa_jwk, "x5c", "x5t#S256"), ec_jwk],
            rs256,
        ),
        "rs256_key_without_optional_members": (
            [_without(rsa_jwk, "alg", "use", "x5c", "x5t#S256")],
            rs256,
        ),
        "es256_key_without_optional_members": (
            [_without(ec_jwk, "alg", "use")],
            es256,
        ),
        # PyJWT cannot read these keys. The SDK ignores them and keeps the
        # other keys of the JWKS.
        "rs256_with_oct_key_without_k": (
            [rsa_jwk, ec_jwk, {"kty": "oct", "kid": "oct-1"}],
            rs256,
        ),
        "es256_with_oct_key_without_k": (
            [{"kty": "oct", "kid": "oct-1", "use": "sig", "alg": "HS256"}, ec_jwk],
            es256,
        ),
        "rs256_with_key_with_alg_none": (
            [{"kty": "FUTURE", "kid": "future-2", "alg": "none"}, rsa_jwk, ec_jwk],
            rs256,
        ),
        "es256_with_key_with_alg_none": (
            [rsa_jwk, ec_jwk, {**rsa_jwk, "kid": "rsa-2", "alg": "none"}],
            es256,
        ),
        "rs256_with_key_with_alg_list": (
            [{**ec_jwk, "kid": "ec-2", "alg": ["ES256"]}, rsa_jwk],
            rs256,
        ),
        "es256_with_key_with_alg_object": (
            [ec_jwk, {**rsa_jwk, "kid": "rsa-2", "alg": {"name": "RS256"}}],
            es256,
        ),
        # An RSA key and an EC key have the same kid. The SDK selects the
        # key for the algorithm of the token, in each order of the keys.
        "rs256_shared_kid_rsa_then_ec": ([shared_rsa_jwk, shared_ec_jwk], shared_rs256),
        "rs256_shared_kid_ec_then_rsa": ([shared_ec_jwk, shared_rsa_jwk], shared_rs256),
        "es256_shared_kid_rsa_then_ec": ([shared_rsa_jwk, shared_ec_jwk], shared_es256),
        "es256_shared_kid_ec_then_rsa": ([shared_ec_jwk, shared_rsa_jwk], shared_es256),
        # The first key with the kid is not a key for the algorithm.
        "rs256_shared_kid_ps256_key_first": (
            [{**shared_rsa_jwk, "alg": "PS256"}, shared_rsa_jwk],
            shared_rs256,
        ),
        "es256_shared_kid_p384_key_first": (
            [{**keys.p384_jwk, "kid": "shared"}, shared_ec_jwk],
            shared_es256,
        ),
    }


def _refused_token_cases(keys):
    """Map each case to ``(JWKS members, token)``. No token must verify.

    The header of the token is not acceptable, or the JWKS has no key for
    the token. The SDK must refuse the token before PyJWT verifies it.
    """
    rsa_jwk, ec_jwk = keys.rsa_jwk, keys.ec_jwk
    jwks = [rsa_jwk, ec_jwk]
    rs256, es256 = keys.rs256_token(), keys.es256_token()
    sign_rs256, sign_es256 = keys.sign_rs256, keys.sign_es256
    shared_rsa_jwk, shared_ec_jwk = (
        {**rsa_jwk, "kid": "shared"},
        {**ec_jwk, "kid": "shared"},
    )
    shared_p384_jwk = {**keys.p384_jwk, "kid": "shared"}

    def sign_p384(data):
        return _ecdsa_signature(keys.p384_private, data)

    def sign_hmac_with(private_key, digest=hashlib.sha256):
        secret = _public_pem(private_key)
        return lambda data: hmac.new(secret, data, digest).digest()

    es256_for_p384 = _compact_jws({"alg": "ES256", "kid": "p384-1"}, sign_p384)
    return {
        # Algorithm confusion: the header algorithm and the key do not agree.
        "rs256_header_ec_kid_ecdsa_signature": (
            jwks,
            _compact_jws({"alg": "RS256", "kid": "ec-1"}, sign_es256),
        ),
        "rs256_header_ec_kid_rsa_signature": (
            jwks,
            _compact_jws({"alg": "RS256", "kid": "ec-1"}, sign_rs256),
        ),
        "es256_header_rsa_kid_rsa_signature": (
            jwks,
            _compact_jws({"alg": "ES256", "kid": "rsa-1"}, sign_rs256),
        ),
        "es256_header_rsa_kid_ecdsa_signature": (
            jwks,
            _compact_jws({"alg": "ES256", "kid": "rsa-1"}, sign_es256),
        ),
        "hs256_rsa_public_key_as_secret": (
            jwks,
            _compact_jws(
                {"alg": "HS256", "kid": "rsa-1"}, sign_hmac_with(keys.rsa_private)
            ),
        ),
        "hs256_ec_public_key_as_secret": (
            jwks,
            _compact_jws(
                {"alg": "HS256", "kid": "ec-1"}, sign_hmac_with(keys.ec_private)
            ),
        ),
        "hs384_rsa_public_key_as_secret": (
            jwks,
            _compact_jws(
                {"alg": "HS384", "kid": "rsa-1"},
                sign_hmac_with(keys.rsa_private, hashlib.sha384),
            ),
        ),
        "hs512_rsa_public_key_as_secret": (
            jwks,
            _compact_jws(
                {"alg": "HS512", "kid": "rsa-1"},
                sign_hmac_with(keys.rsa_private, hashlib.sha512),
            ),
        ),
        "alg_none": (
            jwks,
            _compact_jws({"alg": "none", "kid": "rsa-1"}, lambda data: b""),
        ),
        "alg_none_with_rsa_signature": (
            jwks,
            _compact_jws({"alg": "none", "kid": "rsa-1"}, sign_rs256),
        ),
        "alg_missing": (jwks, _compact_jws({"kid": "rsa-1"}, sign_rs256)),
        # A correct signature, but the algorithm is not in the allow-list.
        "rs256_in_lowercase": (
            jwks,
            _compact_jws({"alg": "rs256", "kid": "rsa-1"}, sign_rs256),
        ),
        "es256_in_lowercase": (
            jwks,
            _compact_jws({"alg": "es256", "kid": "ec-1"}, sign_es256),
        ),
        "ps256_rsa_key": (
            jwks,
            _compact_jws(
                {"alg": "PS256", "kid": "rsa-1"},
                lambda data: _rsa_pss_signature(keys.rsa_private, data),
            ),
        ),
        "rs384_rsa_key": (
            jwks,
            _compact_jws(
                {"alg": "RS384", "kid": "rsa-1"},
                lambda data: _rsa_signature(keys.rsa_private, data, hashes.SHA384()),
            ),
        ),
        "rs512_rsa_key": (
            jwks,
            _compact_jws(
                {"alg": "RS512", "kid": "rsa-1"},
                lambda data: _rsa_signature(keys.rsa_private, data, hashes.SHA512()),
            ),
        ),
        "es384_p384_key": (
            [*jwks, keys.p384_jwk],
            _compact_jws(
                {"alg": "ES384", "kid": "p384-1"},
                lambda data: _ecdsa_signature(keys.p384_private, data, hashes.SHA384()),
            ),
        ),
        "eddsa_okp_key": (
            [*jwks, keys.okp_jwk],
            _compact_jws({"alg": "EdDSA", "kid": "okp-1"}, keys.okp_private.sign),
        ),
        # A correct signature, but the header has a "crit" member.
        "rs256_crit_unknown_extension": (
            jwks,
            _compact_jws(
                {
                    "alg": "RS256",
                    "kid": "rsa-1",
                    "crit": ["urn:example:ext"],
                    "urn:example:ext": True,
                },
                sign_rs256,
            ),
        ),
        "es256_crit_unknown_extension": (
            jwks,
            _compact_jws(
                {
                    "alg": "ES256",
                    "kid": "ec-1",
                    "crit": ["urn:example:ext"],
                    "urn:example:ext": True,
                },
                sign_es256,
            ),
        ),
        "rs256_crit_b64": (
            jwks,
            _compact_jws(
                {"alg": "RS256", "kid": "rsa-1", "crit": ["b64"], "b64": True},
                sign_rs256,
            ),
        ),
        "es256_crit_b64": (
            jwks,
            _compact_jws(
                {"alg": "ES256", "kid": "ec-1", "crit": ["b64"], "b64": True},
                sign_es256,
            ),
        ),
        "es256_crit_empty": (
            jwks,
            _compact_jws({"alg": "ES256", "kid": "ec-1", "crit": []}, sign_es256),
        ),
        # The key that the kid names is not a key for the algorithm.
        "es256_kid_names_p384_key": ([*jwks, keys.p384_jwk], es256_for_p384),
        "es256_kid_names_p384_key_with_alg_es256": (
            [*jwks, {**keys.p384_jwk, "alg": "ES256"}],
            es256_for_p384,
        ),
        "rs256_key_with_alg_ps256": ([{**rsa_jwk, "alg": "PS256"}, ec_jwk], rs256),
        "rs256_key_with_alg_es256": ([{**rsa_jwk, "alg": "ES256"}, ec_jwk], rs256),
        "es256_key_with_alg_es384": ([rsa_jwk, {**ec_jwk, "alg": "ES384"}], es256),
        "es256_key_with_alg_rs256": ([rsa_jwk, {**ec_jwk, "alg": "RS256"}], es256),
        "es256_key_with_alg_in_lowercase": (
            [rsa_jwk, {**ec_jwk, "alg": "es256"}],
            es256,
        ),
        "rs256_key_with_use_enc": ([{**rsa_jwk, "use": "enc"}, ec_jwk], rs256),
        "es256_key_with_use_enc": ([rsa_jwk, {**ec_jwk, "use": "enc"}], es256),
        "rs256_key_with_alg_none": ([{**rsa_jwk, "alg": "none"}, ec_jwk], rs256),
        "es256_key_with_alg_none": ([rsa_jwk, {**ec_jwk, "alg": "none"}], es256),
        # No usable key has the kid of the token.
        "rs256_unknown_kid": (jwks, keys.rs256_token(kid="rsa-unknown")),
        "es256_unknown_kid": (jwks, keys.es256_token(kid="ec-unknown")),
        "rs256_no_kid": (jwks, _compact_jws({"alg": "RS256"}, sign_rs256)),
        "es256_no_kid": (jwks, _compact_jws({"alg": "ES256"}, sign_es256)),
        "rs256_kid_is_a_number": (
            jwks,
            _compact_jws({"alg": "RS256", "kid": 7}, sign_rs256),
        ),
        "es256_key_off_curve": (
            [rsa_jwk, {**ec_jwk, "x": _b64url_uint(1, 32), "y": _b64url_uint(1, 32)}],
            es256,
        ),
        "es256_key_with_alg_list": ([rsa_jwk, {**ec_jwk, "alg": ["ES256"]}], es256),
        "es256_only_key_without_point": ([_without(ec_jwk, "x", "y")], es256),
        "rs256_empty_jwks": ([], rs256),
        # Two keys have the kid of the token. No key is a key for the
        # algorithm of the token.
        "rs256_shared_kid_without_rsa_key": (
            [shared_ec_jwk, shared_p384_jwk],
            keys.rs256_token(kid="shared"),
        ),
        "es256_shared_kid_without_p256_key": (
            [shared_rsa_jwk, shared_p384_jwk],
            keys.es256_token(kid="shared"),
        ),
    }


def _bad_signature_cases(keys):
    """Map each case to ``(JWKS members, token)``. No token must verify.

    The header and the key are acceptable, but the signature is not correct.
    """
    jwks = [keys.rsa_jwk, keys.ec_jwk]
    rs256, es256 = keys.rs256_token(), keys.es256_token()
    return {
        "rs256_other_key": (
            jwks,
            _compact_jws(
                {"alg": "RS256", "kid": "rsa-1"},
                lambda data: _rsa_signature(keys.other_rsa_private, data),
            ),
        ),
        "es256_other_key": (
            jwks,
            _compact_jws(
                {"alg": "ES256", "kid": "ec-1"},
                lambda data: _ecdsa_signature(keys.other_ec_private, data),
            ),
        ),
        "rs256_tampered_signature": (jwks, _with_signature(rs256, _flip_last_bit)),
        "es256_tampered_signature": (jwks, _with_signature(es256, _flip_last_bit)),
        "es256_signature_63_bytes": (
            jwks,
            _with_signature(es256, lambda signature: signature[:-1]),
        ),
        "es256_signature_65_bytes": (
            jwks,
            _with_signature(es256, lambda signature: signature + b"\x00"),
        ),
        "es256_signature_empty": (jwks, _with_signature(es256, lambda signature: b"")),
        "es256_signature_in_der_form": (
            jwks,
            _compact_jws(
                {"alg": "ES256", "kid": "ec-1"},
                lambda data: _ecdsa_der_signature(keys.ec_private, data),
            ),
        ),
    }


_KEYS = _SigningKeys()
_VALID_TOKENS = _valid_token_cases(_KEYS)
_REFUSED_TOKENS = _refused_token_cases(_KEYS)
_INVALID_TOKENS = {**_REFUSED_TOKENS, **_bad_signature_cases(_KEYS)}


class TestSealUnseal:
    def test_seal_unseal_roundtrip(self):
        data = {"access_token": "abc", "user": {"id": "user_01"}}
        sealed = seal_data(data, COOKIE_PASSWORD)
        assert isinstance(sealed, str)
        result = unseal_data(sealed, COOKIE_PASSWORD)
        assert result == data

    def test_seal_data_returns_string(self):
        sealed = seal_data({"key": "value"}, COOKIE_PASSWORD)
        assert isinstance(sealed, str)

    def test_unseal_wrong_key(self):
        other_key = Fernet.generate_key().decode("utf-8")
        sealed = seal_data({"key": "value"}, COOKIE_PASSWORD)
        with pytest.raises(InvalidToken):
            unseal_data(sealed, other_key)

    def test_unseal_corrupted_data(self):
        with pytest.raises(Exception):
            unseal_data("not-valid-fernet-data", COOKIE_PASSWORD)


class TestSealSessionFromAuthResponse:
    def test_seal_and_unseal(self):
        sealed = seal_session_from_auth_response(
            access_token="at_123",
            refresh_token="rt_456",
            user={"id": "user_01", "email": "test@example.com"},
            cookie_password=COOKIE_PASSWORD,
        )
        data = unseal_data(sealed, COOKIE_PASSWORD)
        assert data["access_token"] == "at_123"
        assert data["user"]["id"] == "user_01"

    def test_seal_without_impersonator(self):
        sealed = seal_session_from_auth_response(
            access_token="at_123",
            refresh_token="rt_456",
            user={"id": "user_01", "email": "test@example.com"},
            cookie_password=COOKIE_PASSWORD,
        )
        data = unseal_data(sealed, COOKIE_PASSWORD)
        assert "impersonator" not in data

    def test_seal_with_impersonator(self):
        sealed = seal_session_from_auth_response(
            access_token="at_123",
            refresh_token="rt_456",
            user={"id": "user_01", "email": "test@example.com"},
            impersonator={"email": "admin@example.com"},
            cookie_password=COOKIE_PASSWORD,
        )
        data = unseal_data(sealed, COOKIE_PASSWORD)
        assert data["impersonator"]["email"] == "admin@example.com"


class TestSession:
    def setup_method(self):
        self.private_key, self.public_key = _generate_rsa_key_pair()
        self.workos = WorkOSClient(
            api_key="sk_test_123", client_id="client_test_123", max_retries=0
        )

    def teardown_method(self):
        self.workos.close()

    def _make_sealed_session(self, access_token, refresh_token="rt_123", user=None):
        data = {"access_token": access_token, "refresh_token": refresh_token}
        if user:
            data["user"] = user
        return seal_data(data, COOKIE_PASSWORD)

    def _mock_jwks(self):
        mock_jwks = MagicMock()
        mock_jwks.get_signing_key_from_jwt.return_value = _signing_key(self.public_key)
        return mock_jwks

    def test_session_cookie_password_required(self):
        with pytest.raises(ValueError, match="cookie_password is required"):
            Session(client=self.workos, session_data="anything", cookie_password="")

    def test_session_authenticate_no_session_data(self):
        session = Session(
            client=self.workos, session_data="", cookie_password=COOKIE_PASSWORD
        )
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert (
            result.reason
            == AuthenticateWithSessionCookieFailureReason.NO_SESSION_COOKIE_PROVIDED
        )

    def test_session_authenticate_invalid_sealed_data(self):
        session = Session(
            client=self.workos,
            session_data="garbage-data",
            cookie_password=COOKIE_PASSWORD,
        )
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert (
            result.reason
            == AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE
        )

    def test_session_authenticate_no_access_token(self):
        sealed = seal_data({"refresh_token": "rt"}, COOKIE_PASSWORD)
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert (
            result.reason
            == AuthenticateWithSessionCookieFailureReason.INVALID_SESSION_COOKIE
        )

    def test_session_authenticate_success(self):
        token = _make_jwt(self.private_key)
        sealed = self._make_sealed_session(
            access_token=token, user={"id": "user_01", "email": "test@example.com"}
        )
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"
        assert result.organization_id == "org_01"
        assert result.role == "admin"
        assert result.permissions == ["read", "write"]

    @pytest.mark.parametrize(
        "claims",
        [
            {"sub_profile": "ai_agent"},
            {"sub_type": "authkit"},
            {"auth_time": None},
            {"auth_time": "1700000000"},
            {"sid": None},
            {"sid": 123},
        ],
    )
    def test_session_authenticate_rejects_non_user_access_token(self, claims):
        token = _make_jwt(self.private_key, claims=claims)
        sealed = self._make_sealed_session(access_token=token)
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    def test_session_authenticate_accepts_user_sub_profile(self):
        token = _make_jwt(self.private_key, claims={"sub_profile": "user"})
        sealed = self._make_sealed_session(access_token=token)
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)

    def test_session_authenticate_expired_jwt(self):
        token = _make_jwt(self.private_key, expired=True)
        sealed = self._make_sealed_session(access_token=token)
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    def _authenticate_with_client(self, client, claims=None):
        token = _make_jwt(self.private_key, claims=claims)
        sealed = self._make_sealed_session(access_token=token)
        session = Session(
            client=client, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()
        return session.authenticate()

    def test_session_authenticate_ignores_issuer_when_not_configured(self):
        result = self._authenticate_with_client(
            self.workos, claims={"iss": "https://other.example.com"}
        )
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)

    def test_session_authenticate_accepts_configured_issuer(self):
        client = WorkOSClient(
            api_key="sk_test_123",
            client_id="client_test_123",
            jwt_issuer="https://api.workos.com/user_management/client_test_123",
            max_retries=0,
        )
        try:
            result = self._authenticate_with_client(
                client,
                claims={
                    "iss": "https://api.workos.com/user_management/client_test_123"
                },
            )
        finally:
            client.close()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)

    def test_session_authenticate_rejects_mismatched_issuer(self):
        client = WorkOSClient(
            api_key="sk_test_123",
            client_id="client_test_123",
            jwt_issuer="https://api.workos.com",
            max_retries=0,
        )
        try:
            result = self._authenticate_with_client(
                client, claims={"iss": "https://other.example.com"}
            )
        finally:
            client.close()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    def test_session_authenticate_accepts_any_listed_issuer(self):
        client = WorkOSClient(
            api_key="sk_test_123",
            client_id="client_test_123",
            jwt_issuer=["https://api.workos.com", "https://auth.example.com"],
            max_retries=0,
        )
        try:
            result = self._authenticate_with_client(
                client, claims={"iss": "https://auth.example.com"}
            )
        finally:
            client.close()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)

    def test_session_authenticate_reads_issuer_list_from_env(self, monkeypatch):
        monkeypatch.setenv(
            "WORKOS_ISSUER", "https://api.workos.com, https://auth.example.com,"
        )
        client = WorkOSClient(
            api_key="sk_test_123", client_id="client_test_123", max_retries=0
        )
        try:
            assert client._jwt_issuer == [
                "https://api.workos.com",
                "https://auth.example.com",
            ]
            result = self._authenticate_with_client(
                client, claims={"iss": "https://auth.example.com"}
            )
        finally:
            client.close()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)

    def test_session_empty_issuer_list_rejects_all_tokens(self):
        client = WorkOSClient(
            api_key="sk_test_123",
            client_id="client_test_123",
            jwt_issuer=[],
            max_retries=0,
        )
        try:
            assert client._jwt_issuer == []
            result = self._authenticate_with_client(
                client, claims={"iss": "https://api.workos.com"}
            )
        finally:
            client.close()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    def _refresh_with_client(self, client, claims=None):
        new_token = _make_jwt(self.private_key, claims=claims)
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=client, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()
        session._client.request_raw = MagicMock(
            return_value={
                "access_token": new_token,
                "refresh_token": "rt_new",
                "user": {"id": "user_01"},
            }
        )
        return session.refresh()

    def test_session_refresh_accepts_configured_issuer(self):
        client = WorkOSClient(
            api_key="sk_test_123",
            client_id="client_test_123",
            jwt_issuer="https://api.workos.com",
            max_retries=0,
        )
        try:
            result = self._refresh_with_client(
                client, claims={"iss": "https://api.workos.com"}
            )
        finally:
            client.close()
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)

    def test_session_refresh_rejects_mismatched_issuer(self):
        client = WorkOSClient(
            api_key="sk_test_123",
            client_id="client_test_123",
            jwt_issuer="https://api.workos.com",
            max_retries=0,
        )
        try:
            result = self._refresh_with_client(
                client, claims={"iss": "https://other.example.com"}
            )
        finally:
            client.close()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    def test_session_single_env_issuer_stays_string(self, monkeypatch):
        monkeypatch.setenv("WORKOS_ISSUER", "https://api.workos.com")
        client = WorkOSClient(
            api_key="sk_test_123", client_id="client_test_123", max_retries=0
        )
        try:
            assert client._jwt_issuer == "https://api.workos.com"
        finally:
            client.close()

    def test_session_refresh_invalid_session(self):
        session = Session(
            client=self.workos, session_data="garbage", cookie_password=COOKIE_PASSWORD
        )
        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated

    def test_session_refresh_missing_refresh_token(self):
        sealed = seal_data({"access_token": "at"}, COOKIE_PASSWORD)
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)

    def test_session_refresh_success(self):
        new_token = _make_jwt(self.private_key)
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()

        api_response = {
            "access_token": new_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01", "email": "test@example.com"},
            "authentication_method": "Password",
        }
        session._client.request_raw = MagicMock(return_value=api_response)

        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"
        assert result.organization_id == "org_01"
        assert result.user == {"id": "user_01", "email": "test@example.com"}

        unsealed = unseal_data(result.sealed_session, COOKIE_PASSWORD)
        assert unsealed["access_token"] == new_token
        assert unsealed["refresh_token"] == "rt_new"
        assert unsealed["user"]["id"] == "user_01"

        assert session.session_data == result.sealed_session

    def test_session_refresh_seals_client_side_without_sealed_session_in_response(self):
        """Regression: API response never contains sealed_session; the SDK must seal locally."""
        new_token = _make_jwt(self.private_key)
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()

        api_response = {
            "access_token": new_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
            "authentication_method": "Password",
        }
        session._client.request_raw = MagicMock(return_value=api_response)

        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.sealed_session
        unsealed = unseal_data(result.sealed_session, COOKIE_PASSWORD)
        assert unsealed["access_token"] == new_token
        assert unsealed["refresh_token"] == "rt_new"

    def test_session_refresh_with_impersonator(self):
        new_token = _make_jwt(self.private_key)
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()

        api_response = {
            "access_token": new_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
            "impersonator": {"email": "admin@example.com"},
            "authentication_method": "Password",
        }
        session._client.request_raw = MagicMock(return_value=api_response)

        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.impersonator == {"email": "admin@example.com"}
        unsealed = unseal_data(result.sealed_session, COOKIE_PASSWORD)
        assert unsealed["impersonator"]["email"] == "admin@example.com"

    def test_session_refresh_does_not_send_session_param(self):
        """The session/seal_session param should not be sent to the API."""
        new_token = _make_jwt(self.private_key)
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()

        api_response = {
            "access_token": new_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
            "authentication_method": "Password",
        }
        session._client.request_raw = MagicMock(return_value=api_response)

        session.refresh()

        call_kwargs = session._client.request_raw.call_args
        sent_body = call_kwargs.kwargs.get("body") or call_kwargs[1].get("body")
        assert "session" not in sent_body

    def test_session_refresh_round_trip_authenticate(self):
        """The sealed cookie produced by refresh() must be re-authenticatable."""
        new_token = _make_jwt(self.private_key)
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks()

        api_response = {
            "access_token": new_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01", "email": "test@example.com"},
            "authentication_method": "Password",
        }
        session._client.request_raw = MagicMock(return_value=api_response)

        refresh_result = session.refresh()
        assert isinstance(refresh_result, RefreshWithSessionCookieSuccessResponse)

        new_session = Session(
            client=self.workos,
            session_data=refresh_result.sealed_session,
            cookie_password=COOKIE_PASSWORD,
        )
        new_session.jwks = self._mock_jwks()

        auth_result = new_session.authenticate()
        assert isinstance(auth_result, AuthenticateWithSessionCookieSuccessResponse)
        assert auth_result.authenticated
        assert auth_result.session_id == "session_01"
        assert auth_result.user == {"id": "user_01", "email": "test@example.com"}

    def test_session_refresh_maps_auth_error_to_refresh_denied(self):
        """AuthenticationError from request_raw maps to REFRESH_DENIED via except."""
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session._client.request_raw = MagicMock(
            side_effect=AuthenticationError("unauthorized")
        )

        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert (
            result.reason == AuthenticateWithSessionCookieFailureReason.REFRESH_DENIED
        )

    def test_session_refresh_missing_access_token_returns_refresh_denied(self):
        """A malformed 2xx response missing access_token returns REFRESH_DENIED."""
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session._client.request_raw = MagicMock(return_value={})

        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert (
            result.reason == AuthenticateWithSessionCookieFailureReason.REFRESH_DENIED
        )

    def test_session_refresh_missing_sid_returns_invalid_jwt(self):
        """A JWT without sid returns INVALID_JWT and preserves prior session."""
        no_sid_token = _make_jwt(self.private_key, claims={"sid": ""})
        original_sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos,
            session_data=original_sealed,
            cookie_password=COOKIE_PASSWORD,
        )
        session.jwks = self._mock_jwks()

        api_response = {
            "access_token": no_sid_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
        }
        session._client.request_raw = MagicMock(return_value=api_response)

        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    def test_session_refresh_invalid_jwt_returns_invalid_jwt(self):
        """A JWT with bad signature maps to INVALID_JWT via the decode guard."""
        _, other_public_key = _generate_rsa_key_pair()
        wrong_key_private, _ = _generate_rsa_key_pair()
        bad_token = _make_jwt(wrong_key_private)
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        original_sealed = sealed
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        mock_jwks = MagicMock()
        mock_jwks.get_signing_key_from_jwt.return_value = _signing_key(other_public_key)
        session.jwks = mock_jwks

        api_response = {
            "access_token": bad_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
        }
        session._client.request_raw = MagicMock(return_value=api_response)

        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    def test_session_refresh_jwks_error_returns_invalid_jwt(self):
        """A JWKS lookup failure maps to INVALID_JWT, not a raw string."""
        import jwt as pyjwt_lib

        new_token = _make_jwt(self.private_key)
        original_sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = Session(
            client=self.workos,
            session_data=original_sealed,
            cookie_password=COOKIE_PASSWORD,
        )
        mock_jwks = MagicMock()
        mock_jwks.get_signing_key_from_jwt.side_effect = (
            pyjwt_lib.exceptions.PyJWKClientError("Unable to find a signing key")
        )
        session.jwks = mock_jwks

        api_response = {
            "access_token": new_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
        }
        session._client.request_raw = MagicMock(return_value=api_response)

        result = session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed


class TestMapRefreshExceptionToReason:
    @pytest.mark.parametrize(
        "exc, expected",
        [
            (
                MfaChallengeError("mfa challenge"),
                AuthenticateWithSessionCookieFailureReason.MFA_CHALLENGE_REQUIRED,
            ),
            (
                MfaEnrollmentError("mfa enrollment"),
                AuthenticateWithSessionCookieFailureReason.MFA_ENROLLMENT_REQUIRED,
            ),
            (
                SsoRequiredError("sso required"),
                AuthenticateWithSessionCookieFailureReason.SSO_REQUIRED,
            ),
            (
                EmailVerificationRequiredError("email verification required"),
                AuthenticateWithSessionCookieFailureReason.EMAIL_VERIFICATION_REQUIRED,
            ),
            (
                OrganizationSelectionRequiredError("org selection required"),
                AuthenticateWithSessionCookieFailureReason.ORGANIZATION_SELECTION_REQUIRED,
            ),
            (
                OrganizationAuthMethodsRequiredError("org auth methods required"),
                AuthenticateWithSessionCookieFailureReason.ORGANIZATION_AUTH_METHODS_REQUIRED,
            ),
            (
                AuthenticationMethodNotAllowedError("method not allowed"),
                AuthenticateWithSessionCookieFailureReason.AUTHENTICATION_METHOD_NOT_ALLOWED,
            ),
            (
                RadarChallengeError("radar challenge"),
                AuthenticateWithSessionCookieFailureReason.RADAR_CHALLENGE_REQUIRED,
            ),
            (
                AuthenticationError("unauthorized"),
                AuthenticateWithSessionCookieFailureReason.REFRESH_DENIED,
            ),
            (
                WorkOSConnectionError("connection failed"),
                AuthenticateWithSessionCookieFailureReason.REFRESH_NETWORK_ERROR,
            ),
            (
                WorkOSTimeoutError("timeout"),
                AuthenticateWithSessionCookieFailureReason.REFRESH_NETWORK_ERROR,
            ),
        ],
    )
    def test_known_exceptions_map_to_reason(self, exc, expected):
        assert _map_refresh_exception_to_reason(exc) == expected

    def test_unknown_exception_falls_back_to_string(self):
        result = _map_refresh_exception_to_reason(RuntimeError("boom"))
        assert result == "boom"


def _seal_access_token(access_token):
    return seal_data(
        {
            "access_token": access_token,
            "refresh_token": "rt_old",
            "user": {"id": "user_01"},
        },
        COOKIE_PASSWORD,
    )


def _refresh_response(access_token):
    return {
        "access_token": access_token,
        "refresh_token": "rt_new",
        "user": {"id": "user_01"},
    }


def _jwks_request_failure():
    return pyjwt.exceptions.PyJWKClientConnectionError(
        'Fail to fetch data from the url, err: "HTTP Error 503: Service Unavailable"'
    )


def _jwks_connection_reset():
    """The error for a connection that stops in the body of the JWKS response.

    PyJWT does not change this error to ``PyJWKClientConnectionError``.
    """
    return ConnectionResetError("Connection reset by peer")


# JWKS documents from which PyJWT gets no usable key. The last entries are
# errors that the JWKS request raises: for a body that is not JSON, for a body
# with too many levels, and an error of a type that PyJWT does not document.
_UNUSABLE_JWKS_DOCUMENTS = {
    "empty_keys": {"document": {"keys": []}},
    "no_keys_member": {"document": {}},
    "keys_not_a_list": {"document": {"keys": "rsa-1"}},
    "not_an_object": {"document": ["rsa-1"]},
    "only_unusable_keys": {"keys": [_KEYS.akp_jwk, _KEYS.unknown_kty_jwk]},
    "only_unreadable_keys": {
        "keys": [
            {"kty": "FOO", "kid": "foo-1", "alg": "none"},
            {"kty": "oct", "kid": "sym-1"},
            {**_KEYS.ec_jwk, "alg": ["ES256"]},
        ]
    },
    "not_json": {"error": json.JSONDecodeError("Expecting value", "<html>", 0)},
    "too_many_levels": {
        "error": RecursionError("maximum recursion depth exceeded while decoding")
    },
    "error_of_another_type": {"error": RuntimeError("the JWKS is not correct")},
}


class TestSessionSigningKeys:
    """RS256 and ES256 access tokens, verified with the JWKS key that the kid names."""

    def setup_method(self):
        self.workos = WorkOSClient(
            api_key="sk_test_123", client_id="client_test_123", max_retries=0
        )

    def teardown_method(self):
        self.workos.close()

    def _session(self, jwks, access_token, client=None):
        session = Session(
            client=client or self.workos,
            session_data=_seal_access_token(access_token),
            cookie_password=COOKIE_PASSWORD,
        )
        session.jwks = jwks
        return session

    def _authenticate(self, jwks_keys, access_token):
        return self._session(_StaticJWKSClient(jwks_keys), access_token).authenticate()

    def _refresh(self, jwks, new_access_token):
        session = self._session(jwks, "at_old")
        session._client.request_raw = MagicMock(
            return_value=_refresh_response(new_access_token)
        )
        return session, session.session_data, session.refresh()

    def test_access_token_algorithms_are_rs256_and_es256(self):
        assert session_module._ACCESS_TOKEN_ALGORITHMS == ("RS256", "ES256")
        assert Session._JWK_ALGORITHMS == ["RS256", "ES256"]
        assert AsyncSession._JWK_ALGORITHMS == ["RS256", "ES256"]

    @pytest.mark.parametrize("case", _VALID_TOKENS)
    def test_session_authenticate_accepts_token(self, case):
        result = self._authenticate(*_VALID_TOKENS[case])
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"
        assert result.organization_id == "org_01"
        assert result.user == {"id": "user_01"}

    @pytest.mark.parametrize("case", _INVALID_TOKENS)
    def test_session_authenticate_rejects_token(self, case):
        result = self._authenticate(*_INVALID_TOKENS[case])
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize("case", _REFUSED_TOKENS)
    def test_session_authenticate_refuses_token_before_verification(
        self, monkeypatch, case
    ):
        # The SDK makes the algorithm and key checks. It does not rely on
        # the checks of the PyJWT version in use.
        decode = MagicMock(side_effect=AssertionError("jwt.decode was called"))
        monkeypatch.setattr(session_module.jwt, "decode", decode)
        result = self._authenticate(*_REFUSED_TOKENS[case])
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        decode.assert_not_called()

    @pytest.mark.parametrize("case", _VALID_TOKENS)
    def test_session_refresh_accepts_token(self, case):
        jwks_keys, token = _VALID_TOKENS[case]
        session, _, result = self._refresh(_StaticJWKSClient(jwks_keys), token)
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"
        unsealed = unseal_data(result.sealed_session, COOKIE_PASSWORD)
        assert unsealed["access_token"] == token
        assert unsealed["refresh_token"] == "rt_new"
        assert session.session_data == result.sealed_session

    @pytest.mark.parametrize("case", _INVALID_TOKENS)
    def test_session_refresh_rejects_token(self, case):
        jwks_keys, token = _INVALID_TOKENS[case]
        session, original_sealed, result = self._refresh(
            _StaticJWKSClient(jwks_keys), token
        )
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    @pytest.mark.parametrize(
        "claims",
        [
            {"exp": 1},
            {"sub_profile": "ai_agent"},
            {"sub_type": "authkit"},
            {"auth_time": None},
            {"sid": None},
        ],
    )
    def test_session_authenticate_keeps_claim_checks_for_es256_token(self, claims):
        result = self._authenticate([_KEYS.ec_jwk], _KEYS.es256_token(claims=claims))
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize(
        "iss, accepted",
        [("https://api.workos.com", True), ("https://other.example.com", False)],
    )
    def test_session_authenticate_keeps_issuer_check_for_es256_token(
        self, iss, accepted
    ):
        client = WorkOSClient(
            api_key="sk_test_123",
            client_id="client_test_123",
            jwt_issuer="https://api.workos.com",
            max_retries=0,
        )
        try:
            session = self._session(
                _StaticJWKSClient([_KEYS.ec_jwk]),
                _KEYS.es256_token(claims={"iss": iss}),
                client=client,
            )
            result = session.authenticate()
        finally:
            client.close()
        assert result.authenticated is accepted
        if not accepted:
            assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
            assert (
                result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
            )

    @pytest.mark.parametrize(
        "case", ["es384_p384_key", "eddsa_okp_key", "hs256_rsa_public_key_as_secret"]
    )
    def test_session_allow_list_does_not_follow_the_class_attribute(
        self, monkeypatch, case
    ):
        monkeypatch.setattr(
            Session,
            "_JWK_ALGORITHMS",
            ["RS256", "ES256", "ES384", "EdDSA", "HS256", "none"],
        )
        result = self._authenticate(*_INVALID_TOKENS[case])
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize(
        "case", ["hs256_rsa_public_key_as_secret", "alg_none", "ps256_rsa_key"]
    )
    def test_session_makes_no_jwks_request_for_other_algorithms(self, case):
        jwks_keys, token = _INVALID_TOKENS[case]
        jwks = _StaticJWKSClient(jwks_keys)
        result = self._session(jwks, token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert jwks.fetch_count == 0

    def test_session_get_logout_url_with_es256_token(self):
        session = self._session(
            _StaticJWKSClient([_KEYS.rsa_jwk, _KEYS.ec_jwk]), _KEYS.es256_token()
        )
        assert "session_id=session_01" in session.get_logout_url()

    def test_session_unknown_kid_does_not_get_jwks_again_in_cooldown(self):
        # The first request for the JWKS starts the cooldown.
        jwks = _StaticJWKSClient([_KEYS.rsa_jwk, _KEYS.ec_jwk])
        session = self._session(jwks, _KEYS.es256_token(kid="ec-unknown"))
        for _ in range(3):
            result = session.authenticate()
            assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
            assert (
                result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
            )
        assert jwks.fetch_count == 1

    def test_session_unknown_kid_gets_jwks_again_after_cooldown(self, monkeypatch):
        clock = _Clock(monkeypatch)
        jwks = _StaticJWKSClient([_KEYS.rsa_jwk], cooldown_duration=30)
        session = self._session(jwks, _KEYS.es256_token())
        assert not session.authenticate().authenticated
        assert jwks.fetch_count == 1

        jwks.keys.append(_KEYS.ec_jwk)
        clock.advance(29)
        assert not session.authenticate().authenticated
        assert jwks.fetch_count == 1

        clock.advance(1)
        assert session.authenticate().authenticated
        assert jwks.fetch_count == 2

    def test_session_jwks_client_keeps_keys_for_lifespan(self, monkeypatch):
        clock = _Clock(monkeypatch)
        jwks = _StaticJWKSClient([_KEYS.rsa_jwk], lifespan=300)
        session = self._session(jwks, _KEYS.rs256_token())
        for _ in range(3):
            assert session.authenticate().authenticated
        clock.advance(299)
        assert session.authenticate().authenticated
        assert jwks.fetch_count == 1

        clock.advance(1)
        assert session.authenticate().authenticated
        assert jwks.fetch_count == 2

    def test_session_jwks_client_ignores_keys_that_pyjwt_cannot_read(self):
        jwks = _StaticJWKSClient(
            [
                {"kty": "FOO", "kid": "foo-1", "alg": "none"},
                {"kty": "oct", "kid": "sym-1"},
                {**_KEYS.ec_jwk, "kid": "ec-2", "alg": ["ES256"]},
                "not-a-key",
                _KEYS.rsa_jwk,
                _KEYS.ec_jwk,
            ]
        )
        assert [key.key_id for key in jwks.get_jwk_set()] == ["rsa-1", "ec-1"]
        assert jwks.fetch_count == 1

    def test_session_jwks_client_selects_key_by_kid_and_algorithm(self):
        jwks = _StaticJWKSClient(
            [{**_KEYS.ec_jwk, "kid": "shared"}, {**_KEYS.rsa_jwk, "kid": "shared"}]
        )
        rsa_key = jwks.get_signing_key_from_jwt(_KEYS.rs256_token(kid="shared"))
        ec_key = jwks.get_signing_key_from_jwt(_KEYS.es256_token(kid="shared"))
        assert (rsa_key.key_id, rsa_key.key_type) == ("shared", "RSA")
        assert (ec_key.key_id, ec_key.key_type) == ("shared", "EC")
        assert jwks.fetch_count == 1

    @pytest.mark.parametrize(
        "case", ["rs256", "es256", "rs256_ec_then_rsa", "es256_rsa_then_ec"]
    )
    def test_session_accepts_token_from_replacement_jwks_client(self, case):
        # Code that replaces ``session.jwks`` can give any ``PyJWKClient``.
        jwks_keys, token = _VALID_TOKENS[case]
        result = self._session(_PlainJWKSClient(jwks_keys), token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)
        assert result.session_id == "session_01"

    @pytest.mark.parametrize(
        "case",
        [
            "rs256_key_with_alg_ps256",
            "es256_key_with_alg_rs256",
            "rs256_key_with_use_enc",
            "es256_kid_names_p384_key",
            "es256_kid_names_p384_key_with_alg_es256",
            "rs256_unknown_kid",
        ],
    )
    def test_session_checks_key_from_replacement_jwks_client(self, monkeypatch, case):
        # A ``PyJWKClient`` selects a key by its kid only. The SDK makes sure
        # that the key is a key for the algorithm of the token.
        decode = MagicMock(side_effect=AssertionError("jwt.decode was called"))
        monkeypatch.setattr(session_module.jwt, "decode", decode)
        jwks_keys, token = _REFUSED_TOKENS[case]
        result = self._session(_PlainJWKSClient(jwks_keys), token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        decode.assert_not_called()

    def test_session_authenticate_finds_key_added_to_jwks(self):
        jwks = _StaticJWKSClient([_KEYS.rsa_jwk], cooldown_duration=0)
        first = self._session(jwks, _KEYS.rs256_token()).authenticate()
        assert isinstance(first, AuthenticateWithSessionCookieSuccessResponse)

        jwks.keys.append(_KEYS.ec_jwk)
        second = self._session(jwks, _KEYS.es256_token()).authenticate()
        assert isinstance(second, AuthenticateWithSessionCookieSuccessResponse)
        assert jwks.fetch_count == 2

    @pytest.mark.parametrize("case", _UNUSABLE_JWKS_DOCUMENTS)
    def test_session_authenticate_rejects_token_when_jwks_has_no_usable_key(self, case):
        jwks = _StaticJWKSClient(**_UNUSABLE_JWKS_DOCUMENTS[case])
        result = self._session(jwks, _KEYS.es256_token()).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize("case", _UNUSABLE_JWKS_DOCUMENTS)
    def test_session_refresh_rejects_token_when_jwks_has_no_usable_key(self, case):
        jwks = _StaticJWKSClient(**_UNUSABLE_JWKS_DOCUMENTS[case])
        session, original_sealed, result = self._refresh(jwks, _KEYS.es256_token())
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    def test_session_authenticate_raises_when_jwks_request_fails(self):
        # A JWKS request failure is not a defect of the token. This change
        # keeps the result that each method had for it.
        jwks = _StaticJWKSClient(error=_jwks_request_failure())
        session = self._session(jwks, _KEYS.es256_token())
        with pytest.raises(pyjwt.exceptions.PyJWKClientConnectionError):
            session.authenticate()

    def test_session_refresh_returns_invalid_jwt_when_jwks_request_fails(self):
        jwks = _StaticJWKSClient(error=_jwks_request_failure())
        session, original_sealed, result = self._refresh(jwks, _KEYS.es256_token())
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    def test_session_authenticate_raises_when_jwks_connection_resets(self):
        # This error is also a JWKS request failure, not a defect of the
        # JWKS. Each method keeps the result that it had for it.
        jwks = _StaticJWKSClient(error=_jwks_connection_reset())
        session = self._session(jwks, _KEYS.es256_token())
        with pytest.raises(ConnectionResetError):
            session.authenticate()

    def test_session_refresh_keeps_reason_when_jwks_connection_resets(self):
        error = _jwks_connection_reset()
        jwks = _StaticJWKSClient(error=error)
        session, original_sealed, result = self._refresh(jwks, _KEYS.es256_token())
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == str(error)
        assert session.session_data == original_sealed

    def test_session_jwks_client_sends_user_agent_and_limits_refetch_rate(self):
        session = Session(
            client=self.workos, session_data="sealed", cookie_password=COOKIE_PASSWORD
        )
        assert isinstance(session.jwks, pyjwt.PyJWKClient)
        assert isinstance(session.jwks, session_module._JWKSClient)
        assert session.jwks.uri == f"{self.workos.base_url}sso/jwks/client_test_123"
        api_headers = self.workos._build_headers("get", None, None)
        assert session.jwks.headers == {"User-Agent": api_headers["User-Agent"]}
        assert session.jwks.cooldown_duration > 0


@pytest.mark.asyncio
class TestAsyncSessionSigningKeys:
    """The checks of ``TestSessionSigningKeys``, for ``AsyncSession``."""

    def _session(self, client, jwks, access_token):
        session = AsyncSession(
            client=client,
            session_data=_seal_access_token(access_token),
            cookie_password=COOKIE_PASSWORD,
        )
        session.jwks = jwks
        return session

    async def _refresh(self, client, jwks, new_access_token):
        session = self._session(client, jwks, "at_old")
        session._client.request_raw = AsyncMock(
            return_value=_refresh_response(new_access_token)
        )
        return session, session.session_data, await session.refresh()

    @pytest.mark.parametrize("case", _VALID_TOKENS)
    async def test_async_session_authenticate_accepts_token(self, async_workos, case):
        jwks_keys, token = _VALID_TOKENS[case]
        session = self._session(async_workos, _StaticJWKSClient(jwks_keys), token)
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"

    @pytest.mark.parametrize("case", _INVALID_TOKENS)
    async def test_async_session_authenticate_rejects_token(self, async_workos, case):
        jwks_keys, token = _INVALID_TOKENS[case]
        session = self._session(async_workos, _StaticJWKSClient(jwks_keys), token)
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize("case", _VALID_TOKENS)
    async def test_async_session_refresh_accepts_token(self, async_workos, case):
        jwks_keys, token = _VALID_TOKENS[case]
        session, _, result = await self._refresh(
            async_workos, _StaticJWKSClient(jwks_keys), token
        )
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"
        unsealed = unseal_data(result.sealed_session, COOKIE_PASSWORD)
        assert unsealed["access_token"] == token
        assert session.session_data == result.sealed_session

    @pytest.mark.parametrize("case", _INVALID_TOKENS)
    async def test_async_session_refresh_rejects_token(self, async_workos, case):
        jwks_keys, token = _INVALID_TOKENS[case]
        session, original_sealed, result = await self._refresh(
            async_workos, _StaticJWKSClient(jwks_keys), token
        )
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    async def test_async_session_get_logout_url_with_es256_token(self, async_workos):
        session = self._session(
            async_workos,
            _StaticJWKSClient([_KEYS.rsa_jwk, _KEYS.ec_jwk]),
            _KEYS.es256_token(),
        )
        assert "session_id=session_01" in await session.get_logout_url()

    @pytest.mark.parametrize("case", _UNUSABLE_JWKS_DOCUMENTS)
    async def test_async_session_authenticate_rejects_token_when_jwks_has_no_usable_key(
        self, async_workos, case
    ):
        jwks = _StaticJWKSClient(**_UNUSABLE_JWKS_DOCUMENTS[case])
        result = self._session(async_workos, jwks, _KEYS.es256_token()).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize("case", _UNUSABLE_JWKS_DOCUMENTS)
    async def test_async_session_refresh_rejects_token_when_jwks_has_no_usable_key(
        self, async_workos, case
    ):
        jwks = _StaticJWKSClient(**_UNUSABLE_JWKS_DOCUMENTS[case])
        session, original_sealed, result = await self._refresh(
            async_workos, jwks, _KEYS.es256_token()
        )
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    async def test_async_session_authenticate_raises_when_jwks_request_fails(
        self, async_workos
    ):
        jwks = _StaticJWKSClient(error=_jwks_request_failure())
        session = self._session(async_workos, jwks, _KEYS.es256_token())
        with pytest.raises(pyjwt.exceptions.PyJWKClientConnectionError):
            session.authenticate()

    async def test_async_session_refresh_returns_invalid_jwt_when_jwks_request_fails(
        self, async_workos
    ):
        jwks = _StaticJWKSClient(error=_jwks_request_failure())
        session, original_sealed, result = await self._refresh(
            async_workos, jwks, _KEYS.es256_token()
        )
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    async def test_async_session_authenticate_raises_when_jwks_connection_resets(
        self, async_workos
    ):
        jwks = _StaticJWKSClient(error=_jwks_connection_reset())
        session = self._session(async_workos, jwks, _KEYS.es256_token())
        with pytest.raises(ConnectionResetError):
            session.authenticate()

    async def test_async_session_refresh_keeps_reason_when_jwks_connection_resets(
        self, async_workos
    ):
        error = _jwks_connection_reset()
        jwks = _StaticJWKSClient(error=error)
        session, original_sealed, result = await self._refresh(
            async_workos, jwks, _KEYS.es256_token()
        )
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == str(error)
        assert session.session_data == original_sealed


@pytest.mark.asyncio
class TestAsyncSession:
    def _mock_jwks(self, public_key):
        mock_jwks = MagicMock()
        mock_jwks.get_signing_key_from_jwt.return_value = _signing_key(public_key)
        return mock_jwks

    async def test_async_session_authenticate_no_data(self, async_workos):
        session = AsyncSession(
            client=async_workos, session_data="", cookie_password=COOKIE_PASSWORD
        )
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)

    async def test_async_session_authenticate_success(self, async_workos):
        private_key, public_key = _generate_rsa_key_pair()
        token = _make_jwt(private_key)
        sealed = seal_data(
            {"access_token": token, "refresh_token": "rt", "user": {"id": "u1"}},
            COOKIE_PASSWORD,
        )
        session = AsyncSession(
            client=async_workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks(public_key)
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)
        assert result.session_id == "session_01"

    async def test_async_session_authenticate_rejects_agent_access_token(
        self, async_workos
    ):
        private_key, public_key = _generate_rsa_key_pair()
        token = _make_jwt(private_key, claims={"sub_profile": "ai_agent"})
        sealed = seal_data(
            {"access_token": token, "refresh_token": "rt", "user": {"id": "u1"}},
            COOKIE_PASSWORD,
        )
        session = AsyncSession(
            client=async_workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks(public_key)
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    async def test_async_session_authenticate_rejects_mismatched_issuer(self):
        private_key, public_key = _generate_rsa_key_pair()
        token = _make_jwt(private_key, claims={"iss": "https://other.example.com"})
        sealed = seal_data(
            {"access_token": token, "refresh_token": "rt", "user": {"id": "u1"}},
            COOKIE_PASSWORD,
        )
        client = AsyncWorkOSClient(
            api_key="sk_test_123",
            client_id="client_test_123",
            jwt_issuer=["https://api.workos.com", "https://auth.example.com"],
        )
        try:
            session = AsyncSession(
                client=client, session_data=sealed, cookie_password=COOKIE_PASSWORD
            )
            session.jwks = self._mock_jwks(public_key)
            result = session.authenticate()
        finally:
            await client.close()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    async def _refresh_with_issuer(self, jwt_issuer, iss):
        from unittest.mock import AsyncMock

        private_key, public_key = _generate_rsa_key_pair()
        new_token = _make_jwt(private_key, claims={"iss": iss})
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        client = AsyncWorkOSClient(
            api_key="sk_test_123", client_id="client_test_123", jwt_issuer=jwt_issuer
        )
        try:
            session = AsyncSession(
                client=client, session_data=sealed, cookie_password=COOKIE_PASSWORD
            )
            session.jwks = self._mock_jwks(public_key)
            session._client.request_raw = AsyncMock(
                return_value={
                    "access_token": new_token,
                    "refresh_token": "rt_new",
                    "user": {"id": "user_01"},
                }
            )
            return await session.refresh()
        finally:
            await client.close()

    async def test_async_session_refresh_accepts_configured_issuer(self):
        result = await self._refresh_with_issuer(
            ["https://api.workos.com", "https://auth.example.com"],
            "https://auth.example.com",
        )
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)

    async def test_async_session_refresh_rejects_mismatched_issuer(self):
        result = await self._refresh_with_issuer(
            "https://api.workos.com", "https://other.example.com"
        )
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    async def test_async_session_refresh_success(self, async_workos):
        from unittest.mock import AsyncMock

        private_key, public_key = _generate_rsa_key_pair()
        new_token = _make_jwt(private_key)
        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = AsyncSession(
            client=async_workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session.jwks = self._mock_jwks(public_key)

        api_response = {
            "access_token": new_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01", "email": "test@example.com"},
            "authentication_method": "Password",
        }
        session._client.request_raw = AsyncMock(return_value=api_response)

        result = await session.refresh()
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"

        unsealed = unseal_data(result.sealed_session, COOKIE_PASSWORD)
        assert unsealed["access_token"] == new_token
        assert unsealed["refresh_token"] == "rt_new"

    async def test_async_session_refresh_maps_auth_error_to_refresh_denied(
        self, async_workos
    ):
        from unittest.mock import AsyncMock

        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = AsyncSession(
            client=async_workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session._client.request_raw = AsyncMock(
            side_effect=AuthenticationError("unauthorized")
        )

        result = await session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert (
            result.reason == AuthenticateWithSessionCookieFailureReason.REFRESH_DENIED
        )

    async def test_async_session_refresh_missing_access_token_returns_refresh_denied(
        self, async_workos
    ):
        from unittest.mock import AsyncMock

        sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = AsyncSession(
            client=async_workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        session._client.request_raw = AsyncMock(return_value={})

        result = await session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert (
            result.reason == AuthenticateWithSessionCookieFailureReason.REFRESH_DENIED
        )

    async def test_async_session_refresh_missing_sid_returns_invalid_jwt(
        self, async_workos
    ):
        from unittest.mock import AsyncMock

        private_key, public_key = _generate_rsa_key_pair()
        no_sid_token = _make_jwt(private_key, claims={"sid": ""})
        original_sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = AsyncSession(
            client=async_workos,
            session_data=original_sealed,
            cookie_password=COOKIE_PASSWORD,
        )
        session.jwks = self._mock_jwks(public_key)

        api_response = {
            "access_token": no_sid_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
        }
        session._client.request_raw = AsyncMock(return_value=api_response)

        result = await session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    async def test_async_session_refresh_invalid_jwt_returns_invalid_jwt(
        self, async_workos
    ):
        from unittest.mock import AsyncMock

        sign_private, _ = _generate_rsa_key_pair()
        _, verify_public = _generate_rsa_key_pair()
        bad_token = _make_jwt(sign_private)
        original_sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = AsyncSession(
            client=async_workos,
            session_data=original_sealed,
            cookie_password=COOKIE_PASSWORD,
        )
        session.jwks = self._mock_jwks(verify_public)

        api_response = {
            "access_token": bad_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
        }
        session._client.request_raw = AsyncMock(return_value=api_response)

        result = await session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    async def test_async_session_refresh_jwks_error_returns_invalid_jwt(
        self, async_workos
    ):
        import jwt as pyjwt_lib
        from unittest.mock import AsyncMock

        private_key, _ = _generate_rsa_key_pair()
        new_token = _make_jwt(private_key)
        original_sealed = seal_data(
            {"refresh_token": "rt_old", "user": {"id": "user_01"}}, COOKIE_PASSWORD
        )
        session = AsyncSession(
            client=async_workos,
            session_data=original_sealed,
            cookie_password=COOKIE_PASSWORD,
        )
        mock_jwks = MagicMock()
        mock_jwks.get_signing_key_from_jwt.side_effect = (
            pyjwt_lib.exceptions.PyJWKClientError("Unable to find a signing key")
        )
        session.jwks = mock_jwks

        api_response = {
            "access_token": new_token,
            "refresh_token": "rt_new",
            "user": {"id": "user_01"},
        }
        session._client.request_raw = AsyncMock(return_value=api_response)

        result = await session.refresh()
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed


_NO_EXP = object()

# ``exp`` claims that the SDK refuses. The string of digits names a time in
# the future.
_REFUSED_EXP_CLAIMS = {
    "no_exp": _NO_EXP,
    "exp_null": None,
    "exp_string_of_digits": str(int(time.time()) + 3600),
}

# ``exp`` claims that the SDK accepts. Each number names a time in the future.
_ACCEPTED_EXP_CLAIMS = {
    "exp_integer": int(time.time()) + 3600,
    "exp_number_with_fraction": int(time.time()) + 3600.5,
}


def _token_with_exp(exp):
    """An RS256 access token with a correct signature.

    ``exp`` is the value of the ``exp`` claim. ``_NO_EXP`` gives a token that
    has no ``exp`` claim.
    """
    payload = _jwt_payload()
    if exp is _NO_EXP:
        del payload["exp"]
    else:
        payload["exp"] = exp
    signing_input = ".".join(
        _b64url(json.dumps(part, separators=(",", ":")).encode("utf-8"))
        for part in ({"typ": "JWT", "alg": "RS256", "kid": "rsa-1"}, payload)
    )
    signature = _KEYS.sign_rs256(signing_input.encode("ascii"))
    return f"{signing_input}.{_b64url(signature)}"


# Map each case to ``(claims, whether the exp claim is a JSON number)``.
_EXP_CLAIM_TYPES = {
    "integer": ({"exp": 1700000000}, True),
    "number_with_fraction": ({"exp": 1700000000.5}, True),
    "no_exp": ({}, False),
    "null": ({"exp": None}, False),
    "string_of_digits": ({"exp": "1700000000"}, False),
    "boolean": ({"exp": True}, False),
    "array": ({"exp": [1700000000]}, False),
}


@pytest.mark.parametrize("case", _EXP_CLAIM_TYPES)
def test_has_numeric_exp(case):
    claims, numeric = _EXP_CLAIM_TYPES[case]
    assert session_module._has_numeric_exp(claims) is numeric


@pytest.fixture
def without_exp_type_check(monkeypatch):
    """Stops the type check of the SDK. Then only PyJWT examines ``exp``."""
    monkeypatch.setattr(session_module, "_has_numeric_exp", lambda claims: True)


class TestSessionExpClaim:
    """An access token must have an ``exp`` claim that is a number."""

    def setup_method(self):
        self.workos = WorkOSClient(
            api_key="sk_test_123", client_id="client_test_123", max_retries=0
        )

    def teardown_method(self):
        self.workos.close()

    def _session(self, access_token):
        session = Session(
            client=self.workos,
            session_data=_seal_access_token(access_token),
            cookie_password=COOKIE_PASSWORD,
        )
        session.jwks = _StaticJWKSClient([_KEYS.rsa_jwk])
        return session

    def _refresh(self, new_access_token):
        session = self._session("at_old")
        session._client.request_raw = MagicMock(
            return_value=_refresh_response(new_access_token)
        )
        return session, session.session_data, session.refresh()

    @pytest.mark.parametrize("case", _REFUSED_EXP_CLAIMS)
    def test_session_authenticate_rejects_token_without_numeric_exp(self, case):
        token = _token_with_exp(_REFUSED_EXP_CLAIMS[case])
        result = self._session(token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize("case", _REFUSED_EXP_CLAIMS)
    def test_session_refresh_rejects_token_without_numeric_exp(self, case):
        token = _token_with_exp(_REFUSED_EXP_CLAIMS[case])
        session, original_sealed, result = self._refresh(token)
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    # PyJWT gets ``exp`` as a required claim. Thus PyJWT refuses a token that
    # has no ``exp`` claim.
    @pytest.mark.usefixtures("without_exp_type_check")
    def test_session_authenticate_requires_exp_in_pyjwt(self):
        result = self._session(_token_with_exp(_NO_EXP)).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.usefixtures("without_exp_type_check")
    def test_session_refresh_requires_exp_in_pyjwt(self):
        session, original_sealed, result = self._refresh(_token_with_exp(_NO_EXP))
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    @pytest.mark.parametrize("case", _ACCEPTED_EXP_CLAIMS)
    def test_session_authenticate_accepts_token_with_numeric_exp(self, case):
        token = _token_with_exp(_ACCEPTED_EXP_CLAIMS[case])
        result = self._session(token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"

    @pytest.mark.parametrize("case", _ACCEPTED_EXP_CLAIMS)
    def test_session_refresh_accepts_token_with_numeric_exp(self, case):
        token = _token_with_exp(_ACCEPTED_EXP_CLAIMS[case])
        session, _, result = self._refresh(token)
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"
        unsealed = unseal_data(result.sealed_session, COOKIE_PASSWORD)
        assert unsealed["access_token"] == token
        assert session.session_data == result.sealed_session


@pytest.mark.asyncio
class TestAsyncSessionExpClaim:
    """The checks of ``TestSessionExpClaim``, for ``AsyncSession``."""

    def _session(self, client, access_token):
        session = AsyncSession(
            client=client,
            session_data=_seal_access_token(access_token),
            cookie_password=COOKIE_PASSWORD,
        )
        session.jwks = _StaticJWKSClient([_KEYS.rsa_jwk])
        return session

    async def _refresh(self, client, new_access_token):
        session = self._session(client, "at_old")
        session._client.request_raw = AsyncMock(
            return_value=_refresh_response(new_access_token)
        )
        return session, session.session_data, await session.refresh()

    @pytest.mark.parametrize("case", _REFUSED_EXP_CLAIMS)
    async def test_async_session_authenticate_rejects_token_without_numeric_exp(
        self, async_workos, case
    ):
        token = _token_with_exp(_REFUSED_EXP_CLAIMS[case])
        result = self._session(async_workos, token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize("case", _REFUSED_EXP_CLAIMS)
    async def test_async_session_refresh_rejects_token_without_numeric_exp(
        self, async_workos, case
    ):
        token = _token_with_exp(_REFUSED_EXP_CLAIMS[case])
        session, original_sealed, result = await self._refresh(async_workos, token)
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert not result.authenticated
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    @pytest.mark.usefixtures("without_exp_type_check")
    async def test_async_session_authenticate_requires_exp_in_pyjwt(self, async_workos):
        session = self._session(async_workos, _token_with_exp(_NO_EXP))
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.usefixtures("without_exp_type_check")
    async def test_async_session_refresh_requires_exp_in_pyjwt(self, async_workos):
        session, original_sealed, result = await self._refresh(
            async_workos, _token_with_exp(_NO_EXP)
        )
        assert isinstance(result, RefreshWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert session.session_data == original_sealed

    @pytest.mark.parametrize("case", _ACCEPTED_EXP_CLAIMS)
    async def test_async_session_authenticate_accepts_token_with_numeric_exp(
        self, async_workos, case
    ):
        token = _token_with_exp(_ACCEPTED_EXP_CLAIMS[case])
        result = self._session(async_workos, token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"

    @pytest.mark.parametrize("case", _ACCEPTED_EXP_CLAIMS)
    async def test_async_session_refresh_accepts_token_with_numeric_exp(
        self, async_workos, case
    ):
        token = _token_with_exp(_ACCEPTED_EXP_CLAIMS[case])
        session, _, result = await self._refresh(async_workos, token)
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.authenticated
        assert result.session_id == "session_01"
        unsealed = unseal_data(result.sealed_session, COOKIE_PASSWORD)
        assert unsealed["access_token"] == token
        assert session.session_data == result.sealed_session
