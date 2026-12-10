import asyncio
import base64
import datetime
import hashlib
import hmac
import json
import threading
import time
from unittest.mock import AsyncMock, MagicMock

import jwt as pyjwt
import pytest
from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import (
    ec,
    ed448,
    ed25519,
    mldsa,
    padding,
    rsa,
)
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID
from jwt.algorithms import Algorithm, RSAAlgorithm, get_default_algorithms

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
    crv, alg = {
        "secp256r1": ("P-256", "ES256"),
        "secp384r1": ("P-384", "ES384"),
        "secp521r1": ("P-521", "ES512"),
        "secp256k1": ("secp256k1", "ES256K"),
    }[public_key.curve.name]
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


def _okp_jwk(public_key, kid, **members):
    return {
        "kty": "OKP",
        "kid": kid,
        "use": "sig",
        "alg": "EdDSA",
        "crv": "Ed448" if isinstance(public_key, ed448.Ed448PublicKey) else "Ed25519",
        "x": _b64url(
            public_key.public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw
            )
        ),
        **members,
    }


def _private_members(private_key):
    """The JWK members that hold a private key. A JWKS must not have them."""
    if isinstance(private_key, rsa.RSAPrivateKey):
        numbers = private_key.private_numbers()
        return {
            "d": _b64url_uint(numbers.d),
            "p": _b64url_uint(numbers.p),
            "q": _b64url_uint(numbers.q),
            "dp": _b64url_uint(numbers.dmp1),
            "dq": _b64url_uint(numbers.dmq1),
            "qi": _b64url_uint(numbers.iqmp),
        }
    if isinstance(private_key, ec.EllipticCurvePrivateKey):
        size = (private_key.curve.key_size + 7) // 8
        return {"d": _b64url_uint(private_key.private_numbers().private_value, size)}
    return {
        "d": _b64url(
            private_key.private_bytes(
                serialization.Encoding.Raw,
                serialization.PrivateFormat.Raw,
                serialization.NoEncryption(),
            )
        )
    }


def _oct_jwk(secret, kid, **members):
    """A symmetric key. A JWKS for access tokens must not have such a key."""
    return {"kty": "oct", "kid": kid, "use": "sig", "k": _b64url(secret), **members}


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


def _rsa_pss_signature(private_key, signing_input, hash_algorithm=None):
    hash_algorithm = hash_algorithm or hashes.SHA256()
    pss = padding.PSS(
        mgf=padding.MGF1(hash_algorithm), salt_length=hash_algorithm.digest_size
    )
    return private_key.sign(signing_input, pss, hash_algorithm)


def _ecdsa_der_signature(private_key, signing_input, hash_algorithm=None):
    return private_key.sign(signing_input, ec.ECDSA(hash_algorithm or hashes.SHA256()))


def _ecdsa_signature(private_key, signing_input, hash_algorithm=None):
    """The JWS form of an ECDSA signature: r || s, each of the curve size."""
    r, s = decode_dss_signature(
        _ecdsa_der_signature(private_key, signing_input, hash_algorithm)
    )
    size = (private_key.curve.key_size + 7) // 8
    return r.to_bytes(size, "big") + s.to_bytes(size, "big")


def _signer(private_key, algorithm):
    """A function that makes the signature of ``algorithm`` with ``private_key``.

    The function does not make sure that the key is a key for the algorithm.
    Thus a test can sign with a key of another type or curve.
    """
    if algorithm == "EdDSA":
        return private_key.sign
    hash_algorithm = {"256": hashes.SHA256, "384": hashes.SHA384, "512": hashes.SHA512}[
        algorithm[2:5]
    ]()
    sign = {"RS": _rsa_signature, "PS": _rsa_pss_signature, "ES": _ecdsa_signature}[
        algorithm[:2]
    ]
    return lambda data: sign(private_key, data, hash_algorithm)


def _compact_jws(header, sign, claims=None):
    """Make a compact JWS by hand, so that a test controls each part."""
    signing_input = ".".join(
        _b64url(json.dumps(part, separators=(",", ":")).encode("utf-8"))
        for part in ({"typ": "JWT", **header}, _jwt_payload(claims))
    )
    return f"{signing_input}.{_b64url(sign(signing_input.encode('ascii')))}"


def _signed_token(algorithm, kid, private_key, **header):
    """A token with the header ``alg`` and a signature of that algorithm."""
    return _compact_jws(
        {"alg": algorithm, "kid": kid, **header}, _signer(private_key, algorithm)
    )


def _with_signature(token, change):
    """Replace the signature of a compact JWS with ``change(signature)``."""
    signing_input, signature = token.rsplit(".", 1)
    raw = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    return f"{signing_input}.{_b64url(change(raw))}"


def _flip_last_bit(signature):
    return signature[:-1] + bytes([signature[-1] ^ 0x01])


class _LaterAlgorithm(Algorithm):
    """ML-DSA-65 for PyJWT, as a later PyJWT version can have it.

    PyJWT 2.15 has no algorithm with this name and cannot read an ``AKP`` key.
    """

    def prepare_key(self, key):
        if not isinstance(key, mldsa.MLDSA65PublicKey):
            raise pyjwt.exceptions.InvalidKeyError("Not an ML-DSA-65 public key")
        return key

    def sign(self, msg, key):
        raise NotImplementedError

    def verify(self, msg, key, sig):
        try:
            key.verify(sig, msg)
        except InvalidSignature:
            return False
        return True

    @staticmethod
    def to_jwk(key_obj, as_dict=False):
        raise NotImplementedError

    @staticmethod
    def from_jwk(jwk):
        members = json.loads(jwk) if isinstance(jwk, str) else jwk
        if members.get("kty") != "AKP":
            raise pyjwt.exceptions.InvalidKeyError("Not an AKP key")
        public_key = members["pub"]
        return mldsa.MLDSA65PublicKey.from_public_bytes(
            base64.urlsafe_b64decode(public_key + "=" * (-len(public_key) % 4))
        )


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


class _WaitingJWKSClient(_StaticJWKSClient):
    """The JWKS client of the SDK, with an HTTP request that waits for the
    event loop.

    The request gives the event loop a callback and waits until the callback
    runs. ``loop_ran`` is true if the callback ran before the request
    completed. A request on the thread of the event loop stops the loop.
    Then the callback cannot run, and the request continues after
    ``timeout`` seconds.
    """

    def __init__(self, keys, loop, timeout=5.0):
        super().__init__(keys)
        self.loop = loop
        self.timeout = timeout
        self.loop_ran = None

    def fetch_data(self):
        callback_ran = threading.Event()
        self.loop.call_soon_threadsafe(callback_ran.set)
        self.loop_ran = callback_ran.wait(self.timeout)
        return super().fetch_data()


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
        self.p521_private = ec.generate_private_key(ec.SECP521R1())
        self.secp256k1_private = ec.generate_private_key(ec.SECP256K1())
        self.okp_private = ed25519.Ed25519PrivateKey.generate()
        self.ed448_private = ed448.Ed448PrivateKey.generate()
        self.rsa_3072_private = rsa.generate_private_key(
            public_exponent=65537, key_size=3072
        )
        self.rsa_4096_private = rsa.generate_private_key(
            public_exponent=65537, key_size=4096
        )

        # The RSA member has the same members as a key from the WorkOS API.
        self.rsa_jwk = _rsa_jwk(
            self.rsa_private.public_key(),
            "rsa-1",
            **_certificate_members(self.rsa_private),
        )
        self.ec_jwk = _ec_jwk(self.ec_private.public_key(), "ec-1")
        self.p384_jwk = _ec_jwk(self.p384_private.public_key(), "p384-1")
        self.p521_jwk = _ec_jwk(self.p521_private.public_key(), "p521-1")
        self.secp256k1_jwk = _ec_jwk(self.secp256k1_private.public_key(), "k256-1")
        self.okp_jwk = _okp_jwk(self.okp_private.public_key(), "okp-1")
        self.ed448_jwk = _okp_jwk(self.ed448_private.public_key(), "ed448-1")
        self.rsa_3072_jwk = _rsa_jwk(self.rsa_3072_private.public_key(), "rsa-3072")
        self.rsa_4096_jwk = _rsa_jwk(self.rsa_4096_private.public_key(), "rsa-4096")

        # Keys without an ``alg`` member. PyJWT gets the algorithm of such a
        # key from the type and the curve of the key.
        self.rsa_no_alg_jwk = _without(
            _rsa_jwk(self.rsa_private.public_key(), "rsa-no-alg"), "alg"
        )
        self.ec_no_alg_jwk = _without(
            _ec_jwk(self.ec_private.public_key(), "ec-no-alg"), "alg"
        )
        self.p384_no_alg_jwk = _without(
            _ec_jwk(self.p384_private.public_key(), "p384-no-alg"), "alg"
        )
        self.p521_no_alg_jwk = _without(
            _ec_jwk(self.p521_private.public_key(), "p521-no-alg"), "alg"
        )
        self.secp256k1_no_alg_jwk = _without(
            _ec_jwk(self.secp256k1_private.public_key(), "k256-no-alg"), "alg"
        )
        self.okp_no_alg_jwk = _without(
            _okp_jwk(self.okp_private.public_key(), "okp-no-alg"), "alg"
        )
        # PyJWT gets no algorithm from the type and the curve of this key.
        # One algorithm of PyJWT reads the key. The SDK uses that algorithm.
        self.ed448_no_alg_jwk = _without(
            _okp_jwk(self.ed448_private.public_key(), "ed448-no-alg"), "alg"
        )
        # An RSA key of 511 bits without an ``alg`` member. ``cryptography``
        # makes no RSA key pair below 1024 bits. Thus the modulus is the
        # product of two known primes. The key is too small for a PSS
        # signature with SHA-512.
        self.small_rsa_no_alg_jwk = {
            "kty": "RSA",
            "kid": "rsa-small",
            "use": "sig",
            "n": _b64url_uint((2**256 - 189) * (2**255 - 19)),
            "e": "AQAB",
        }

        # Keys that PyJWT cannot read. They must have no effect.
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

    def unreadable_keys(self):
        """Well-formed JWKS members of a type or a curve that PyJWT cannot read."""
        return [
            self.akp_jwk,
            self.unknown_kty_jwk,
            {**self.ec_jwk, "kid": "ec-unknown-crv", "crv": "P-999"},
            {**self.ec_no_alg_jwk, "kid": "ec-unknown-crv-no-alg", "crv": "P-999"},
            {**self.okp_jwk, "kid": "okp-unknown-crv", "crv": "X25519"},
            # The key has no ``alg`` member. No algorithm of PyJWT reads a
            # key on this curve.
            {
                **self.okp_no_alg_jwk,
                "kid": "okp-unknown-crv-no-alg",
                "crv": "X25519",
            },
        ]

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
        **_key_decides_cases(keys),
    }


# A secret for the MAC tokens of the tests.
_MAC_SECRET = hashlib.sha256(b"workos-python tests").digest()

# The RSA algorithms of PyJWT other than RS256. The SDK source has no name of
# an algorithm. The tests have names, because a test makes each signature.
_OTHER_RSA_ALGORITHMS = ("RS384", "RS512", "PS256", "PS384", "PS512")


def _key_decides_cases(keys):
    """Map each case to ``(JWKS members, token)``. Each token must verify.

    The JWKS key decides the algorithm. The SDK has no list of algorithms.
    """
    rsa_jwk, ec_jwk = keys.rsa_jwk, keys.ec_jwk
    jwks = [rsa_jwk, ec_jwk]
    rs256 = keys.rs256_token()
    es384 = _signed_token("ES384", "p384-1", keys.p384_private)
    shared_rsa_jwk = {**rsa_jwk, "kid": "shared"}
    return {
        "rs256_rsa_3072_key": (
            [keys.rsa_3072_jwk],
            _signed_token("RS256", "rsa-3072", keys.rsa_3072_private),
        ),
        "rs256_rsa_4096_key": (
            [keys.rsa_4096_jwk],
            _signed_token("RS256", "rsa-4096", keys.rsa_4096_private),
        ),
        "es384_p384_key": ([*jwks, keys.p384_jwk], es384),
        "es384_p384_key_without_alg": (
            [keys.p384_no_alg_jwk],
            _signed_token("ES384", "p384-no-alg", keys.p384_private),
        ),
        "es512_p521_key": (
            [*jwks, keys.p521_jwk],
            _signed_token("ES512", "p521-1", keys.p521_private),
        ),
        "es512_p521_key_without_alg": (
            [keys.p521_no_alg_jwk],
            _signed_token("ES512", "p521-no-alg", keys.p521_private),
        ),
        "es256k_secp256k1_key": (
            [*jwks, keys.secp256k1_jwk],
            _signed_token("ES256K", "k256-1", keys.secp256k1_private),
        ),
        "es256k_secp256k1_key_without_alg": (
            [keys.secp256k1_no_alg_jwk],
            _signed_token("ES256K", "k256-no-alg", keys.secp256k1_private),
        ),
        "eddsa_okp_key": (
            [*jwks, keys.okp_jwk],
            _signed_token("EdDSA", "okp-1", keys.okp_private),
        ),
        "eddsa_okp_key_without_alg": (
            [keys.okp_no_alg_jwk],
            _signed_token("EdDSA", "okp-no-alg", keys.okp_private),
        ),
        "eddsa_ed448_key": (
            [*jwks, keys.ed448_jwk],
            _signed_token("EdDSA", "ed448-1", keys.ed448_private),
        ),
        # The Ed448 key has no ``alg`` member. PyJWT gets no algorithm from
        # the type and the curve of the key. One algorithm of PyJWT reads the
        # key. The key is the only key of the JWKS, or one of many keys.
        "eddsa_only_ed448_key_without_alg": (
            [keys.ed448_no_alg_jwk],
            _signed_token("EdDSA", "ed448-no-alg", keys.ed448_private),
        ),
        "eddsa_ed448_key_without_alg_with_other_keys": (
            [
                *keys.unreadable_keys(),
                *jwks,
                keys.okp_no_alg_jwk,
                keys.ed448_no_alg_jwk,
                *keys.malformed_members(),
            ],
            _signed_token("EdDSA", "ed448-no-alg", keys.ed448_private),
        ),
        "rs256_with_ed448_key_without_alg": (
            [keys.ed448_no_alg_jwk, rsa_jwk],
            rs256,
        ),
        "eddsa_okp_key_without_alg_with_ed448_key_without_alg": (
            [keys.ed448_no_alg_jwk, keys.okp_no_alg_jwk],
            _signed_token("EdDSA", "okp-no-alg", keys.okp_private),
        ),
        # The RSA key has an ``alg`` member that is the algorithm of the token.
        **{
            f"{algorithm.lower()}_rsa_key_with_alg": (
                [{**rsa_jwk, "alg": algorithm}, ec_jwk],
                _signed_token(algorithm, "rsa-1", keys.rsa_private),
            )
            for algorithm in _OTHER_RSA_ALGORITHMS
        },
        # The RSA key has no ``alg`` member. PyJWT accepts each RSA
        # algorithm for the key.
        **{
            f"{algorithm.lower()}_rsa_key_without_alg": (
                [keys.rsa_no_alg_jwk, ec_jwk],
                _signed_token(algorithm, "rsa-no-alg", keys.rsa_private),
            )
            for algorithm in _OTHER_RSA_ALGORITHMS
        },
        # Two keys have the kid of the token. The SDK selects the key for
        # the algorithm of the token.
        "es384_shared_kid_rsa_then_p384": (
            [shared_rsa_jwk, {**keys.p384_jwk, "kid": "shared"}],
            _signed_token("ES384", "shared", keys.p384_private),
        ),
        "ps256_shared_kid_rs256_key_first": (
            [shared_rsa_jwk, {**shared_rsa_jwk, "alg": "PS256"}],
            _signed_token("PS256", "shared", keys.rsa_private),
        ),
        # PyJWT raises an error for the first key with the kid, because that
        # key is not a key for the algorithm. The SDK continues with the next
        # key.
        "es256_shared_kid_p384_key_with_alg_es256_first": (
            [
                {**keys.p384_jwk, "kid": "shared", "alg": "ES256"},
                {**ec_jwk, "kid": "shared"},
            ],
            keys.es256_token(kid="shared"),
        ),
        "es256_shared_kid_rsa_key_without_alg_first": (
            [
                {**keys.rsa_no_alg_jwk, "kid": "shared"},
                {**keys.ec_no_alg_jwk, "kid": "shared"},
            ],
            keys.es256_token(kid="shared"),
        ),
        "rs256_shared_kid_ec_key_without_alg_first": (
            [
                {**keys.ec_no_alg_jwk, "kid": "shared"},
                {**keys.rsa_no_alg_jwk, "kid": "shared"},
            ],
            keys.rs256_token(kid="shared"),
        ),
        # PyJWT cannot read some keys of the JWKS. The other keys verify.
        "rs256_with_unreadable_keys": ([*keys.unreadable_keys(), rsa_jwk], rs256),
        "es384_with_unreadable_and_malformed_keys": (
            [*keys.malformed_members(), keys.p384_jwk, *keys.unreadable_keys()],
            es384,
        ),
        # The JWKS has a symmetric key and a key with private members. The
        # SDK does not use them. The other keys verify.
        "rs256_with_oct_key": (
            [_oct_jwk(_MAC_SECRET, "oct-1", alg="HS256"), rsa_jwk],
            rs256,
        ),
        "es384_with_key_with_private_members": (
            [
                {**ec_jwk, "kid": "ec-2", **_private_members(keys.ec_private)},
                keys.p384_jwk,
            ],
            es384,
        ),
        # The token cannot give or change the key. These header members have
        # no effect.
        "rs256_with_jwk_jku_x5u_and_x5c_headers": (
            jwks,
            _signed_token("RS256", "rsa-1", keys.rsa_private, **_key_headers(keys)),
        ),
    }


def _key_headers(keys):
    """Token header members that name a key that is not in the JWKS."""
    other_key = keys.other_rsa_private
    return {
        "jwk": _rsa_jwk(other_key.public_key(), "rsa-1"),
        "jku": "https://attacker.example/jwks",
        "x5u": "https://attacker.example/certificate",
        "x5c": _certificate_members(other_key)["x5c"],
    }


def _refused_token_cases(keys):
    """Map each case to ``(JWKS members, token)``. No token must verify.

    The header of the token is not acceptable, or the JWKS has no key for
    the token. The SDK must refuse the token before ``jwt.decode`` gets it.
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

    def sign_hmac(secret, digest=hashlib.sha256):
        return lambda data: hmac.new(secret, data, digest).digest()

    def sign_hmac_with(private_key, digest=hashlib.sha256):
        return sign_hmac(_public_pem(private_key), digest)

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
        # A correct signature, but the ``alg`` member of the header is not a
        # string. A JSON array and a JSON object are not names of algorithms.
        "alg_is_a_list": (
            jwks,
            _compact_jws({"alg": ["RS256"], "kid": "rsa-1"}, sign_rs256),
        ),
        "alg_is_an_object": (
            [keys.rsa_no_alg_jwk],
            _compact_jws({"alg": {"name": "RS256"}, "kid": "rsa-no-alg"}, sign_rs256),
        ),
        # A correct signature, but PyJWT has no algorithm with this name.
        # Names are case-sensitive.
        "rs256_in_lowercase": (
            jwks,
            _compact_jws({"alg": "rs256", "kid": "rsa-1"}, sign_rs256),
        ),
        "es256_in_lowercase": (
            jwks,
            _compact_jws({"alg": "es256", "kid": "ec-1"}, sign_es256),
        ),
        # A correct signature, but the ``alg`` member of the key is not the
        # algorithm of the token.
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
        "ps256_rsa_key_with_alg_ps384": (
            [{**rsa_jwk, "alg": "PS384"}],
            _signed_token("PS256", "rsa-1", keys.rsa_private),
        ),
        "rs256_rsa_key_with_alg_rs384": ([{**rsa_jwk, "alg": "RS384"}], rs256),
        "es384_p384_key_with_alg_es512": (
            [{**keys.p384_jwk, "alg": "ES512"}],
            _signed_token("ES384", "p384-1", keys.p384_private),
        ),
        "eddsa_okp_key_with_alg_es256": (
            [{**keys.okp_jwk, "alg": "ES256"}],
            _signed_token("EdDSA", "okp-1", keys.okp_private),
        ),
        # A correct signature, but the ``alg`` member of the Ed448 key is not
        # the algorithm of the token. The SDK does not read such a key for a
        # different algorithm.
        "eddsa_ed448_key_with_alg_es256": (
            [{**keys.ed448_jwk, "alg": "ES256"}],
            _signed_token("EdDSA", "ed448-1", keys.ed448_private),
        ),
        "eddsa_ed448_key_with_alg_ed448": (
            [{**keys.ed448_jwk, "alg": "Ed448"}],
            _signed_token("EdDSA", "ed448-1", keys.ed448_private),
        ),
        # The key has no ``alg`` member. The algorithm of the token is not an
        # algorithm for the type of the key.
        **{
            f"{algorithm.lower()}_header_{kid.replace('-', '_')}_key_{signature.lower()}_signature": (
                [
                    keys.rsa_no_alg_jwk,
                    keys.ec_no_alg_jwk,
                    keys.okp_no_alg_jwk,
                    keys.ed448_no_alg_jwk,
                ],
                _compact_jws(
                    {"alg": algorithm, "kid": kid}, _signer(private_key, signature)
                ),
            )
            for algorithm, kid, private_key, signature in [
                # The signature is correct for the key that the kid names.
                ("RS256", "ec-no-alg", keys.ec_private, "ES256"),
                ("PS256", "ec-no-alg", keys.ec_private, "ES256"),
                ("RS256", "okp-no-alg", keys.okp_private, "EdDSA"),
                ("ES256", "rsa-no-alg", keys.rsa_private, "RS256"),
                ("ES256", "okp-no-alg", keys.okp_private, "EdDSA"),
                ("EdDSA", "rsa-no-alg", keys.rsa_private, "RS256"),
                ("EdDSA", "ec-no-alg", keys.ec_private, "ES256"),
                ("RS256", "ed448-no-alg", keys.ed448_private, "EdDSA"),
                ("ES256", "ed448-no-alg", keys.ed448_private, "EdDSA"),
                # The signature is correct for the algorithm of the header.
                ("RS256", "ec-no-alg", keys.rsa_private, "RS256"),
                ("ES256", "rsa-no-alg", keys.ec_private, "ES256"),
                ("EdDSA", "rsa-no-alg", keys.okp_private, "EdDSA"),
                ("RS256", "ed448-no-alg", keys.rsa_private, "RS256"),
            ]
        },
        # The key has no ``alg`` member. The curve of the key is not the
        # curve of the algorithm of the token.
        **{
            f"{algorithm.lower()}_header_{kid.replace('-', '_')}_key": (
                [
                    keys.ec_no_alg_jwk,
                    keys.p384_no_alg_jwk,
                    keys.p521_no_alg_jwk,
                    keys.secp256k1_no_alg_jwk,
                ],
                _signed_token(algorithm, kid, private_key),
            )
            for algorithm, kid, private_key in [
                ("ES384", "ec-no-alg", keys.ec_private),
                ("ES512", "ec-no-alg", keys.ec_private),
                ("ES256K", "ec-no-alg", keys.ec_private),
                ("ES256", "p384-no-alg", keys.p384_private),
                ("ES512", "p384-no-alg", keys.p384_private),
                ("ES256", "p521-no-alg", keys.p521_private),
                ("ES384", "p521-no-alg", keys.p521_private),
                ("ES256", "k256-no-alg", keys.secp256k1_private),
            ]
        },
        # The key has no ``alg`` member. A MAC token and an unsigned token do
        # not verify with a public key.
        **{
            f"{algorithm.lower()}_{kid.replace('-', '_')}_public_key_as_secret": (
                [
                    keys.rsa_no_alg_jwk,
                    keys.ec_no_alg_jwk,
                    keys.okp_no_alg_jwk,
                    keys.ed448_no_alg_jwk,
                ],
                _compact_jws(
                    {"alg": algorithm, "kid": kid}, sign_hmac_with(private_key, digest)
                ),
            )
            for algorithm, digest, kid, private_key in [
                ("HS256", hashlib.sha256, "rsa-no-alg", keys.rsa_private),
                ("HS384", hashlib.sha384, "rsa-no-alg", keys.rsa_private),
                ("HS512", hashlib.sha512, "rsa-no-alg", keys.rsa_private),
                ("HS256", hashlib.sha256, "ec-no-alg", keys.ec_private),
                ("HS256", hashlib.sha256, "okp-no-alg", keys.okp_private),
                ("HS256", hashlib.sha256, "ed448-no-alg", keys.ed448_private),
            ]
        },
        "alg_none_rsa_key_without_alg": (
            [keys.rsa_no_alg_jwk],
            _compact_jws({"alg": "none", "kid": "rsa-no-alg"}, lambda data: b""),
        ),
        "alg_none_ec_key_without_alg_with_ecdsa_signature": (
            [keys.ec_no_alg_jwk],
            _compact_jws({"alg": "none", "kid": "ec-no-alg"}, sign_es256),
        ),
        "alg_none_ed448_key_without_alg_with_eddsa_signature": (
            [keys.ed448_no_alg_jwk],
            _compact_jws(
                {"alg": "none", "kid": "ed448-no-alg"}, keys.ed448_private.sign
            ),
        ),
        # The JWKS has a symmetric key with the kid of the token. The SDK
        # does not use a symmetric key.
        **{
            f"{algorithm.lower()}_oct_key_with_kid_of_token": (
                [*jwks, _oct_jwk(_MAC_SECRET, "oct-1", alg=algorithm)],
                _compact_jws(
                    {"alg": algorithm, "kid": "oct-1"}, sign_hmac(_MAC_SECRET, digest)
                ),
            )
            for algorithm, digest in [
                ("HS256", hashlib.sha256),
                ("HS384", hashlib.sha384),
                ("HS512", hashlib.sha512),
            ]
        },
        "hs256_oct_key_without_alg_with_kid_of_token": (
            [_oct_jwk(_MAC_SECRET, "oct-1"), *jwks],
            _compact_jws({"alg": "HS256", "kid": "oct-1"}, sign_hmac(_MAC_SECRET)),
        ),
        # The symmetric key has the kid and the public key bytes of the RSA key.
        "hs256_oct_key_first_with_kid_and_bytes_of_rsa_key": (
            [_oct_jwk(_public_pem(keys.rsa_private), "rsa-1", alg="HS256"), *jwks],
            _compact_jws(
                {"alg": "HS256", "kid": "rsa-1"}, sign_hmac_with(keys.rsa_private)
            ),
        ),
        "hs256_oct_key_last_with_kid_and_bytes_of_rsa_key": (
            [*jwks, _oct_jwk(_public_pem(keys.rsa_private), "rsa-1")],
            _compact_jws(
                {"alg": "HS256", "kid": "rsa-1"}, sign_hmac_with(keys.rsa_private)
            ),
        ),
        "alg_none_oct_key_with_kid_of_token": (
            [*jwks, _oct_jwk(_MAC_SECRET, "oct-1")],
            _compact_jws({"alg": "none", "kid": "oct-1"}, lambda data: b""),
        ),
        # The key that the kid names has private members. The SDK does not
        # use such a key.
        "rs256_key_with_private_members": (
            [{**rsa_jwk, **_private_members(keys.rsa_private)}],
            rs256,
        ),
        "es256_key_with_private_member": (
            [{**ec_jwk, **_private_members(keys.ec_private)}],
            es256,
        ),
        "eddsa_key_with_private_member": (
            [{**keys.okp_jwk, **_private_members(keys.okp_private)}],
            _signed_token("EdDSA", "okp-1", keys.okp_private),
        ),
        "eddsa_ed448_key_without_alg_with_private_member": (
            [{**keys.ed448_no_alg_jwk, **_private_members(keys.ed448_private)}],
            _signed_token("EdDSA", "ed448-no-alg", keys.ed448_private),
        ),
        # The Ed448 key has no ``alg`` member, and its ``use`` member is not
        # ``sig``.
        "eddsa_ed448_key_without_alg_with_use_enc": (
            [{**keys.ed448_no_alg_jwk, "use": "enc"}],
            _signed_token("EdDSA", "ed448-no-alg", keys.ed448_private),
        ),
        # No JWT library has an algorithm with the name in the token.
        "alg_that_no_library_has": (
            jwks,
            _compact_jws({"alg": "WORKOS-TEST-1", "kid": "rsa-1"}, sign_rs256),
        ),
        # No JWT library can read the key that the kid names.
        "es256_key_with_unknown_crv": (
            [*jwks, *keys.unreadable_keys()],
            keys.es256_token(kid="ec-unknown-crv"),
        ),
        "es256_key_without_alg_with_unknown_crv": (
            [*jwks, *keys.unreadable_keys()],
            keys.es256_token(kid="ec-unknown-crv-no-alg"),
        ),
        "eddsa_okp_key_with_unknown_crv": (
            [*jwks, *keys.unreadable_keys()],
            _signed_token("EdDSA", "okp-unknown-crv", keys.okp_private),
        ),
        "eddsa_okp_key_without_alg_with_unknown_crv": (
            [*jwks, *keys.unreadable_keys()],
            _signed_token("EdDSA", "okp-unknown-crv-no-alg", keys.okp_private),
        ),
        "rs256_key_with_unknown_kty": (
            [*jwks, *keys.unreadable_keys()],
            keys.rs256_token(kid="future-1"),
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
        "es384_kid_names_p256_key_with_alg_es384": (
            [{**ec_jwk, "alg": "ES384"}],
            _signed_token("ES384", "ec-1", keys.ec_private),
        ),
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


def _skipped_key_cases(keys):
    """Map each case to ``(JWKS members, token)``. No token must verify.

    The PyJWT version of today cannot read the key that the kid names, and
    the SDK skips the key. A later PyJWT version can read such a key. The
    token does not verify then, because its signature is not correct.
    """
    jwks = [keys.rsa_jwk, keys.ec_jwk, *keys.unreadable_keys()]
    return {
        "ml_dsa_44_akp_key": (
            jwks,
            _compact_jws(
                {"alg": "ML-DSA-44", "kid": "akp-1"}, lambda data: bytes(2420)
            ),
        ),
        # PyJWT gets no algorithm from the type and the curve of the Ed448
        # key. One algorithm of PyJWT reads the key. Thus the SDK does not
        # skip the key. The token does not verify, because its signature is
        # not correct.
        "eddsa_ed448_key_without_alg": (
            [*jwks, keys.ed448_no_alg_jwk],
            _compact_jws(
                {"alg": "EdDSA", "kid": "ed448-no-alg"}, lambda data: bytes(114)
            ),
        ),
    }


def _bad_signature_cases(keys):
    """Map each case to ``(JWKS members, token)``. No token must verify.

    The header and the key are acceptable, but the signature is not correct.
    """
    jwks = [keys.rsa_jwk, keys.ec_jwk]
    new_jwks = [keys.rsa_no_alg_jwk, keys.p384_jwk, keys.p521_jwk, keys.okp_jwk]
    okp_no_alg_jwks = [keys.okp_no_alg_jwk, keys.ed448_no_alg_jwk]
    rs256, es256 = keys.rs256_token(), keys.es256_token()
    es384 = _signed_token("ES384", "p384-1", keys.p384_private)
    es512 = _signed_token("ES512", "p521-1", keys.p521_private)
    eddsa = _signed_token("EdDSA", "okp-1", keys.okp_private)
    ed448_token = _signed_token("EdDSA", "ed448-no-alg", keys.ed448_private)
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
        # The algorithms that the JWKS key decides. The signature of an ES384
        # token has 96 bytes. The signature of an ES512 token has 132 bytes.
        "es384_tampered_signature": (new_jwks, _with_signature(es384, _flip_last_bit)),
        "es384_signature_95_bytes": (
            new_jwks,
            _with_signature(es384, lambda signature: signature[:-1]),
        ),
        "es384_signature_97_bytes": (
            new_jwks,
            _with_signature(es384, lambda signature: signature + b"\x00"),
        ),
        "es384_signature_64_bytes": (
            new_jwks,
            _with_signature(es384, lambda signature: signature[:64]),
        ),
        "es384_signature_in_der_form": (
            new_jwks,
            _compact_jws(
                {"alg": "ES384", "kid": "p384-1"},
                lambda data: _ecdsa_der_signature(
                    keys.p384_private, data, hashes.SHA384()
                ),
            ),
        ),
        "es384_signature_with_sha256": (
            new_jwks,
            _compact_jws(
                {"alg": "ES384", "kid": "p384-1"}, _signer(keys.p384_private, "ES256")
            ),
        ),
        "es512_tampered_signature": (new_jwks, _with_signature(es512, _flip_last_bit)),
        "es512_signature_131_bytes": (
            new_jwks,
            _with_signature(es512, lambda signature: signature[:-1]),
        ),
        "es512_signature_133_bytes": (
            new_jwks,
            _with_signature(es512, lambda signature: signature + b"\x00"),
        ),
        "es512_signature_in_der_form": (
            new_jwks,
            _compact_jws(
                {"alg": "ES512", "kid": "p521-1"},
                lambda data: _ecdsa_der_signature(
                    keys.p521_private, data, hashes.SHA512()
                ),
            ),
        ),
        "eddsa_tampered_signature": (new_jwks, _with_signature(eddsa, _flip_last_bit)),
        "eddsa_signature_63_bytes": (
            new_jwks,
            _with_signature(eddsa, lambda signature: signature[:-1]),
        ),
        "eddsa_signature_65_bytes": (
            new_jwks,
            _with_signature(eddsa, lambda signature: signature + b"\x00"),
        ),
        # The Ed448 key has no ``alg`` member. The signature of a token for
        # an Ed448 key has 114 bytes.
        "eddsa_ed448_tampered_signature": (
            okp_no_alg_jwks,
            _with_signature(ed448_token, _flip_last_bit),
        ),
        "eddsa_ed448_signature_113_bytes": (
            okp_no_alg_jwks,
            _with_signature(ed448_token, lambda signature: signature[:-1]),
        ),
        "eddsa_ed448_signature_115_bytes": (
            okp_no_alg_jwks,
            _with_signature(ed448_token, lambda signature: signature + b"\x00"),
        ),
        "eddsa_ed448_signature_of_zero_bytes": (
            okp_no_alg_jwks,
            _with_signature(ed448_token, lambda signature: bytes(114)),
        ),
        # The two keys are keys for the algorithm of the token. The signature
        # is a signature of the key that the kid does not name.
        "eddsa_ed448_key_ed25519_signature": (
            okp_no_alg_jwks,
            _signed_token("EdDSA", "ed448-no-alg", keys.okp_private),
        ),
        "eddsa_ed25519_key_ed448_signature": (
            okp_no_alg_jwks,
            _signed_token("EdDSA", "okp-no-alg", keys.ed448_private),
        ),
        # The RSA key has no ``alg`` member. The signature must be a signature
        # of the algorithm of the token, not of another RSA algorithm.
        "ps256_header_pkcs1_signature": (
            new_jwks,
            _compact_jws(
                {"alg": "PS256", "kid": "rsa-no-alg"},
                _signer(keys.rsa_private, "RS256"),
            ),
        ),
        "rs256_header_pss_signature": (
            new_jwks,
            _compact_jws(
                {"alg": "RS256", "kid": "rsa-no-alg"},
                _signer(keys.rsa_private, "PS256"),
            ),
        ),
        "rs384_header_sha256_signature": (
            new_jwks,
            _compact_jws(
                {"alg": "RS384", "kid": "rsa-no-alg"},
                _signer(keys.rsa_private, "RS256"),
            ),
        ),
        "ps384_other_key": (
            new_jwks,
            _signed_token("PS384", "rsa-no-alg", keys.other_rsa_private),
        ),
        # The token gives a key in its header and has a signature of that
        # key. The SDK uses the JWKS key only.
        "rs256_signature_of_key_in_jwk_header": (
            jwks,
            _signed_token(
                "RS256", "rsa-1", keys.other_rsa_private, **_key_headers(keys)
            ),
        ),
    }


def _small_rsa_key_cases(keys):
    """Map each case to ``(JWKS members, token)``. No token must verify.

    PyJWT reads the RSA key and accepts the algorithm for the key. The key
    is too small for the hash of the algorithm. Thus the signature check of
    PyJWT raises an error that is not an ``InvalidTokenError``.
    """
    token = _compact_jws({"alg": "PS512", "kid": "rsa-small"}, lambda data: bytes(64))
    return {
        "ps512_small_rsa_key_without_alg": ([keys.small_rsa_no_alg_jwk], token),
        "ps512_small_rsa_key_with_alg": (
            [{**keys.small_rsa_no_alg_jwk, "alg": "PS512"}],
            token,
        ),
    }


# Error types that are not an ``InvalidTokenError``. PyJWT does not change an
# error of these types when its signature check raises it.
_SIGNATURE_CHECK_ERRORS = [
    ValueError,
    TypeError,
    UnsupportedAlgorithm,
    pyjwt.exceptions.InvalidKeyError,
]


def _raise_in_rsa_signature_check(monkeypatch, error):
    """Make the RSA signature check of PyJWT raise an error of type ``error``."""

    def verify(self, msg, key, sig):
        raise error("The signature check cannot continue")

    monkeypatch.setattr(RSAAlgorithm, "verify", verify)


def _lone_surrogate_token_cases(keys):
    """Map each case to ``(JWKS members, token)``. No token must verify.

    Each token has a lone surrogate. A JSON string can hold that character,
    thus a sealed session can hold such a token. PyJWT cannot encode the
    token, and its error is not an ``InvalidTokenError``.
    """
    token = keys.rs256_token()
    header, payload, signature = token.split(".")
    jwks_keys = [keys.rsa_jwk]
    return {
        "lone_surrogate_only": (jwks_keys, "\ud800"),
        "lone_surrogate_after_token": (jwks_keys, token + "\ud800"),
        "lone_surrogate_before_token": (jwks_keys, "\udc00" + token),
        "lone_surrogate_in_signature": (
            jwks_keys,
            f"{header}.{payload}.\ud83d{signature}",
        ),
    }


# Error types that are not an ``InvalidTokenError``. A later PyJWT version can
# raise an error of these types when it reads the header of a token.
_HEADER_READ_ERRORS = [TypeError, RecursionError]


def _raise_in_header_read(monkeypatch, error):
    """Make PyJWT raise an error of type ``error`` when it reads a header."""

    def get_unverified_header(token):
        raise error("PyJWT cannot read the header")

    monkeypatch.setattr(pyjwt, "get_unverified_header", get_unverified_header)


_KEYS = _SigningKeys()
_VALID_TOKENS = _valid_token_cases(_KEYS)
_REFUSED_TOKENS = _refused_token_cases(_KEYS)
_INVALID_TOKENS = {
    **_REFUSED_TOKENS,
    **_skipped_key_cases(_KEYS),
    **_bad_signature_cases(_KEYS),
}
_SMALL_RSA_KEY_TOKENS = _small_rsa_key_cases(_KEYS)
_LONE_SURROGATE_TOKENS = _lone_surrogate_token_cases(_KEYS)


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

    def test_session_authenticate_jwks_error_returns_invalid_jwt(self):
        """A JWKS lookup failure maps to INVALID_JWT instead of raising."""
        token = _make_jwt(self.private_key)
        sealed = self._make_sealed_session(access_token=token)
        session = Session(
            client=self.workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        mock_jwks = MagicMock()
        mock_jwks.get_signing_key_from_jwt.side_effect = (
            pyjwt.exceptions.PyJWKClientError("Unable to find a signing key")
        )
        session.jwks = mock_jwks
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
    "only_unusable_keys": {"keys": _KEYS.unreadable_keys()},
    "only_symmetric_and_private_keys": {
        "keys": [
            _oct_jwk(_MAC_SECRET, "ec-1"),
            {**_KEYS.ec_jwk, **_private_members(_KEYS.ec_private)},
        ]
    },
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


# Tokens for the tests of the call that the SDK makes to ``jwt.decode``.
_PYJWT_CALL_CASES = [
    "rs256",
    "es256",
    "es384_p384_key",
    "eddsa_okp_key",
    "eddsa_only_ed448_key_without_alg",
    "ps256_rsa_key_with_alg",
    "ps384_rsa_key_without_alg",
]


def _assert_pyjwt_got_key_and_no_list_of_algorithms(decode, token, calls):
    """Each call to ``jwt.decode`` has a key with one algorithm and no list.

    PyJWT then accepts the algorithm of the key only.
    """
    assert decode.call_count == calls
    for (decoded_token, signing_key), options in decode.call_args_list:
        assert decoded_token == token
        assert isinstance(signing_key, pyjwt.PyJWK)
        assert signing_key.algorithm_name == pyjwt.get_unverified_header(token)["alg"]
        assert "algorithms" not in options


class TestSessionSigningKeys:
    """Access tokens, verified with the JWKS key that the kid names.

    The JWKS key decides the signature algorithm.
    """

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

    def test_session_has_no_list_of_algorithms(self):
        assert not hasattr(session_module, "_ACCESS_TOKEN_ALGORITHMS")
        assert not hasattr(Session, "_JWK_ALGORITHMS")
        assert not hasattr(AsyncSession, "_JWK_ALGORITHMS")

    @pytest.mark.parametrize("case", _PYJWT_CALL_CASES)
    def test_session_gives_pyjwt_the_key_and_no_list_of_algorithms(
        self, monkeypatch, case
    ):
        jwks_keys, token = _VALID_TOKENS[case]
        decode = MagicMock(wraps=pyjwt.decode)
        monkeypatch.setattr(session_module.jwt, "decode", decode)
        assert self._authenticate(jwks_keys, token).authenticated
        _, _, refreshed = self._refresh(_StaticJWKSClient(jwks_keys), token)
        assert refreshed.authenticated
        _assert_pyjwt_got_key_and_no_list_of_algorithms(decode, token, calls=2)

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
        # The SDK uses the key logic of PyJWT to make the algorithm and key
        # checks. It makes them before ``jwt.decode`` gets the token.
        decode = MagicMock(side_effect=AssertionError("The SDK called jwt.decode"))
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

    def _assert_invalid_jwt_from_authenticate_and_refresh(self, jwks_keys, token):
        result = self._authenticate(jwks_keys, token)
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        session, original_sealed, refreshed = self._refresh(
            _StaticJWKSClient(jwks_keys), token
        )
        assert isinstance(refreshed, RefreshWithSessionCookieErrorResponse)
        assert (
            refreshed.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        )
        assert session.session_data == original_sealed

    # PyJWT gives a warning for an RSA key below 2048 bits. The test ignores
    # that warning.
    @pytest.mark.filterwarnings("ignore::jwt.warnings.InsecureKeyLengthWarning")
    @pytest.mark.parametrize("case", _SMALL_RSA_KEY_TOKENS)
    def test_session_rejects_token_when_rsa_key_is_too_small_for_hash(self, case):
        # ``cryptography`` raises ValueError for this key, and PyJWT does not
        # change that error. The SDK gives the usual failure.
        self._assert_invalid_jwt_from_authenticate_and_refresh(
            *_SMALL_RSA_KEY_TOKENS[case]
        )

    @pytest.mark.parametrize("error", _SIGNATURE_CHECK_ERRORS)
    def test_session_rejects_token_when_signature_check_raises_other_error(
        self, monkeypatch, error
    ):
        # The signature of the token is correct. The test makes the signature
        # check raise an error, as a later library or an old runtime can do.
        _raise_in_rsa_signature_check(monkeypatch, error)
        self._assert_invalid_jwt_from_authenticate_and_refresh(*_VALID_TOKENS["rs256"])

    @pytest.mark.parametrize("case", _LONE_SURROGATE_TOKENS)
    def test_session_rejects_token_that_pyjwt_cannot_encode(self, case):
        # PyJWT raises UnicodeEncodeError for this token, and PyJWT does not
        # change that error. The SDK gives the usual failure.
        self._assert_invalid_jwt_from_authenticate_and_refresh(
            *_LONE_SURROGATE_TOKENS[case]
        )

    @pytest.mark.parametrize("error", _HEADER_READ_ERRORS)
    def test_session_rejects_token_when_header_read_raises_other_error(
        self, monkeypatch, error
    ):
        # The token is correct. The test makes PyJWT raise an error when it
        # reads the header, as a later library can do.
        _raise_in_header_read(monkeypatch, error)
        self._assert_invalid_jwt_from_authenticate_and_refresh(*_VALID_TOKENS["rs256"])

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
        "case",
        [
            "hs256_rsa_public_key_as_secret",
            "hs256_rsa_no_alg_public_key_as_secret",
            "hs256_oct_key_with_kid_of_token",
            "alg_none",
            "alg_none_rsa_key_without_alg",
            "ps256_rsa_key",
            "es384_header_ec_no_alg_key",
        ],
    )
    def test_session_algorithms_do_not_follow_a_class_attribute(
        self, monkeypatch, case
    ):
        # The JWKS key decides the algorithm. A list of names in a class
        # attribute has no effect.
        monkeypatch.setattr(
            Session,
            "_JWK_ALGORITHMS",
            ["RS256", "ES256", "ES384", "PS256", "EdDSA", "HS256", "none"],
            raising=False,
        )
        result = self._authenticate(*_INVALID_TOKENS[case])
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT

    @pytest.mark.parametrize(
        "case",
        [
            "hs256_rsa_public_key_as_secret",
            "hs384_rsa_public_key_as_secret",
            "hs512_rsa_public_key_as_secret",
            "hs256_rsa_no_alg_public_key_as_secret",
            "hs256_oct_key_with_kid_of_token",
            "hs256_oct_key_first_with_kid_and_bytes_of_rsa_key",
            "alg_none",
            "alg_none_rsa_key_without_alg",
            "alg_none_oct_key_with_kid_of_token",
            "alg_missing",
            "alg_is_a_list",
            "alg_is_an_object",
            "rs256_in_lowercase",
            "alg_that_no_library_has",
        ],
    )
    def test_session_makes_no_jwks_request_for_other_algorithms(self, case):
        # PyJWT has no algorithm with the name in the token, or the algorithm
        # is a MAC or gives no signature. No JWKS key can verify the token.
        # An ``alg`` member that is not a string is not a name.
        jwks_keys, token = _INVALID_TOKENS[case]
        jwks = _StaticJWKSClient(jwks_keys)
        result = self._session(jwks, token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert jwks.fetch_count == 0

    @pytest.mark.parametrize(
        "case", ["ps256_rsa_key", "rs384_rsa_key", "es384_header_ec_no_alg_key"]
    )
    def test_session_makes_jwks_request_when_the_key_decides(self, case):
        # PyJWT has a public key algorithm with the name in the token. The
        # JWKS key decides, thus the SDK must get the JWKS.
        jwks_keys, token = _INVALID_TOKENS[case]
        jwks = _StaticJWKSClient(jwks_keys)
        result = self._session(jwks, token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert jwks.fetch_count == 1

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

    @pytest.mark.parametrize(
        "new_keys",
        [[], _UNUSABLE_JWKS_DOCUMENTS["only_unreadable_keys"]["keys"]],
        ids=["empty_keys", "only_unreadable_keys"],
    )
    def test_session_jwks_client_keeps_keys_when_new_jwks_has_no_readable_key(
        self, monkeypatch, new_keys
    ):
        # The client has the keys of a correct JWKS. A token with an unknown
        # kid then makes the client get the JWKS again. PyJWT can read no key
        # of that JWKS. The client keeps the keys that it has. A token for
        # one of these keys still verifies, with no new request.
        clock = _Clock(monkeypatch)
        jwks = _StaticJWKSClient([_KEYS.rsa_jwk], cooldown_duration=30)
        session = self._session(jwks, _KEYS.rs256_token())
        assert session.authenticate().authenticated
        assert jwks.fetch_count == 1

        clock.advance(30)
        jwks.keys = list(new_keys)
        unknown_kid = self._session(jwks, _KEYS.es256_token(kid="ec-unknown"))
        result = unknown_kid.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert jwks.fetch_count == 2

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

    def test_session_jwks_client_keeps_key_that_one_algorithm_of_pyjwt_reads(self):
        # The keys have no ``alg`` member. PyJWT cannot read them from their
        # type and curve alone. One algorithm of PyJWT reads the Ed448 key.
        # Thus the client keeps that key. No algorithm reads the other keys.
        jwks = _StaticJWKSClient(
            [
                {**_KEYS.okp_no_alg_jwk, "kid": "okp-unknown-crv", "crv": "X25519"},
                {"kty": "oct", "kid": "sym-1"},
                {**_KEYS.ec_no_alg_jwk, "kid": "ec-unknown-crv", "crv": "P-999"},
                _KEYS.ed448_no_alg_jwk,
            ]
        )
        jwk_set = jwks.get_jwk_set()
        assert isinstance(jwk_set, pyjwt.PyJWKSet)
        assert [key.key_id for key in jwk_set] == ["ed448-no-alg"]
        token = _signed_token("EdDSA", "ed448-no-alg", _KEYS.ed448_private)
        signing_key = jwks.get_signing_key_from_jwt(token)
        assert signing_key is jwk_set["ed448-no-alg"]
        assert isinstance(signing_key.key, ed448.Ed448PublicKey)
        assert signing_key.algorithm_name == "EdDSA"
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

    def test_session_jwks_client_gives_key_with_algorithm_of_token(self):
        # The RSA key has no ``alg`` member. One key verifies tokens of each
        # RSA algorithm, and the client does not change the key that it keeps.
        jwks = _StaticJWKSClient([_KEYS.rsa_no_alg_jwk])
        for algorithm in ("RS256", "PS256", "RS384", "RS256"):
            token = _signed_token(algorithm, "rsa-no-alg", _KEYS.rsa_private)
            signing_key = jwks.get_signing_key_from_jwt(token)
            assert signing_key.algorithm_name == algorithm
            assert self._session(jwks, token).authenticate().authenticated
            assert [key.algorithm_name for key in jwks.get_jwk_set()] == ["RS256"]
        assert jwks.fetch_count == 1

    @pytest.mark.parametrize(
        "case",
        [
            "alg_none_rsa_key_without_alg",
            "alg_none_ec_key_without_alg_with_ecdsa_signature",
            "alg_none_oct_key_with_kid_of_token",
            "hs256_rsa_no_alg_public_key_as_secret",
            "hs384_rsa_no_alg_public_key_as_secret",
            "hs512_rsa_no_alg_public_key_as_secret",
            "hs256_ec_no_alg_public_key_as_secret",
            "hs256_okp_no_alg_public_key_as_secret",
            "hs256_oct_key_with_kid_of_token",
            "hs384_oct_key_with_kid_of_token",
            "hs512_oct_key_with_kid_of_token",
            "hs256_oct_key_without_alg_with_kid_of_token",
            "hs256_oct_key_first_with_kid_and_bytes_of_rsa_key",
            "hs256_oct_key_last_with_kid_and_bytes_of_rsa_key",
            "es256_key_with_private_member",
            "rs256_key_with_private_members",
            "eddsa_key_with_private_member",
            "es384_header_ec_no_alg_key",
            "rs256_header_ec_no_alg_key_es256_signature",
            "alg_none_ed448_key_without_alg_with_eddsa_signature",
            "hs256_ed448_no_alg_public_key_as_secret",
            "eddsa_ed448_key_without_alg_with_private_member",
            "eddsa_ed448_key_without_alg_with_use_enc",
            "rs256_header_ed448_no_alg_key_eddsa_signature",
            "es256_header_ed448_no_alg_key_eddsa_signature",
            "alg_is_a_list",
            "alg_is_an_object",
        ],
    )
    def test_session_jwks_client_gives_no_key_for_token(self, case):
        # The client gets the token directly, without the checks that the
        # session makes on the header. The key logic of PyJWT gives no key
        # for an unsigned token or a MAC token. The client gives no
        # symmetric key and no private key.
        jwks_keys, token = _REFUSED_TOKENS[case]
        jwks = _StaticJWKSClient(jwks_keys)
        with pytest.raises(pyjwt.exceptions.PyJWKClientError):
            jwks.get_signing_key_from_jwt(token)

    @pytest.mark.parametrize(
        "case",
        [
            "rs256",
            "es256",
            "rs256_ec_then_rsa",
            "es256_rsa_then_ec",
            "es384_p384_key",
            "es384_p384_key_without_alg",
            "es512_p521_key",
            "eddsa_okp_key",
            "eddsa_okp_key_without_alg",
            "ps256_rsa_key_with_alg",
            "rs384_rsa_key_with_alg",
        ],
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
            "ps256_rsa_key",
            "es384_kid_names_p256_key_with_alg_es384",
            "es384_header_ec_no_alg_key",
            "rs256_header_ec_no_alg_key_es256_signature",
            "es256_header_rsa_no_alg_key_rs256_signature",
            "hs256_oct_key_with_kid_of_token",
            "hs256_rsa_no_alg_public_key_as_secret",
            "alg_none_rsa_key_without_alg",
            "es256_key_with_private_member",
            "rs256_key_with_private_members",
            "eddsa_key_with_private_member",
        ],
    )
    def test_session_checks_key_from_replacement_jwks_client(self, monkeypatch, case):
        # A ``PyJWKClient`` selects a key by its kid only. The SDK makes sure
        # that the key is a key for the algorithm of the token.
        decode = MagicMock(side_effect=AssertionError("The SDK called jwt.decode"))
        monkeypatch.setattr(session_module.jwt, "decode", decode)
        jwks_keys, token = _REFUSED_TOKENS[case]
        result = self._session(_PlainJWKSClient(jwks_keys), token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        decode.assert_not_called()

    @pytest.mark.parametrize(
        "jwk, token",
        [
            (
                {**_KEYS.ec_jwk, **_private_members(_KEYS.ec_private)},
                _KEYS.es256_token(),
            ),
            (
                {**_KEYS.okp_jwk, **_private_members(_KEYS.okp_private)},
                _signed_token("EdDSA", "okp-1", _KEYS.okp_private),
            ),
            (
                {**_KEYS.rsa_jwk, **_private_members(_KEYS.rsa_private)},
                _KEYS.rs256_token(),
            ),
            ({**_KEYS.rsa_jwk, "use": "enc"}, _KEYS.rs256_token()),
            ({**_KEYS.ec_jwk, "use": "enc"}, _KEYS.es256_token()),
            ({**_KEYS.ec_jwk, "use": "sig-and-enc"}, _KEYS.es256_token()),
        ],
        ids=[
            "ec_key_with_private_member",
            "okp_key_with_private_member",
            "rsa_key_with_private_members",
            "rsa_key_with_use_enc",
            "ec_key_with_use_enc",
            "ec_key_with_unknown_use",
        ],
    )
    def test_session_refuses_key_that_replacement_jwks_client_must_not_give(
        self, monkeypatch, jwk, token
    ):
        # A replacement for ``session.jwks`` gives the key directly. PyJWT
        # reads a key with private members as a private key, and it does not
        # read the ``use`` member. Thus the SDK makes these two checks.
        decode = MagicMock(side_effect=AssertionError("The SDK called jwt.decode"))
        monkeypatch.setattr(session_module.jwt, "decode", decode)
        jwks = MagicMock()
        jwks.get_signing_key_from_jwt.return_value = pyjwt.PyJWK(jwk)
        result = self._session(jwks, token).authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        decode.assert_not_called()

    def test_session_replacement_jwks_client_uses_algorithm_that_pyjwt_gave_to_key(
        self,
    ):
        # A ``PyJWK`` from a replacement client does not show if its JWK has
        # an ``alg`` member. PyJWT gives RS256 to an RSA key without ``alg``.
        # For such a key, the SDK then accepts RS256 only. The client of the
        # SDK knows that the key has no ``alg`` member, and accepts PS256.
        jwks_keys = [_KEYS.rsa_no_alg_jwk]
        rs256 = _signed_token("RS256", "rsa-no-alg", _KEYS.rsa_private)
        ps256 = _signed_token("PS256", "rsa-no-alg", _KEYS.rsa_private)
        accepted = self._session(_PlainJWKSClient(jwks_keys), rs256).authenticate()
        refused = self._session(_PlainJWKSClient(jwks_keys), ps256).authenticate()
        assert isinstance(accepted, AuthenticateWithSessionCookieSuccessResponse)
        assert isinstance(refused, AuthenticateWithSessionCookieErrorResponse)
        assert refused.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        assert self._authenticate(jwks_keys, ps256).authenticated

    def test_session_accepts_algorithm_that_pyjwt_gets_later(self, monkeypatch):
        # The SDK has no list of algorithms. This test gives PyJWT one more
        # algorithm, as a later PyJWT version can have it. The SDK code does
        # not change, and the SDK accepts a token of that algorithm.
        try:
            private_key = mldsa.MLDSA65PrivateKey.generate()
        except UnsupportedAlgorithm:
            pytest.skip("The OpenSSL of this cryptography build has no ML-DSA")
        algorithms = {
            **get_default_algorithms(),
            "ML-DSA-65": _LaterAlgorithm(),
        }
        monkeypatch.setattr(pyjwt.api_jwk, "get_default_algorithms", lambda: algorithms)
        monkeypatch.setattr(
            session_module, "get_default_algorithms", lambda: algorithms
        )
        akp_jwk = {
            "kty": "AKP",
            "kid": "akp-2",
            "use": "sig",
            "alg": "ML-DSA-65",
            "pub": _b64url(private_key.public_key().public_bytes_raw()),
        }
        jwks_keys = [_KEYS.rsa_jwk, akp_jwk, _KEYS.ec_jwk]
        token = _compact_jws({"alg": "ML-DSA-65", "kid": "akp-2"}, private_key.sign)

        result = self._authenticate(jwks_keys, token)
        assert isinstance(result, AuthenticateWithSessionCookieSuccessResponse)
        assert result.session_id == "session_01"
        _, _, refreshed = self._refresh(_StaticJWKSClient(jwks_keys), token)
        assert isinstance(refreshed, RefreshWithSessionCookieSuccessResponse)
        replaced = self._session(_PlainJWKSClient(jwks_keys), token).authenticate()
        assert isinstance(replaced, AuthenticateWithSessionCookieSuccessResponse)
        assert self._authenticate(jwks_keys, _KEYS.rs256_token()).authenticated
        assert self._authenticate(jwks_keys, _KEYS.es256_token()).authenticated

        # The rules for the later algorithm are the rules for each algorithm.
        refused_tokens = [
            _with_signature(token, _flip_last_bit),
            _compact_jws({"alg": "ML-DSA-65", "kid": "rsa-1"}, private_key.sign),
            _compact_jws({"alg": "ML-DSA-87", "kid": "akp-2"}, private_key.sign),
            _compact_jws({"alg": "RS256", "kid": "akp-2"}, _KEYS.sign_rs256),
            _compact_jws({"alg": "none", "kid": "akp-2"}, lambda data: b""),
        ]
        for refused_token in refused_tokens:
            refused = self._authenticate(jwks_keys, refused_token)
            assert isinstance(refused, AuthenticateWithSessionCookieErrorResponse)
            assert (
                refused.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
            )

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

    @pytest.mark.parametrize("case", _PYJWT_CALL_CASES)
    async def test_async_session_gives_pyjwt_the_key_and_no_list_of_algorithms(
        self, async_workos, monkeypatch, case
    ):
        jwks_keys, token = _VALID_TOKENS[case]
        decode = MagicMock(wraps=pyjwt.decode)
        monkeypatch.setattr(session_module.jwt, "decode", decode)
        session = self._session(async_workos, _StaticJWKSClient(jwks_keys), token)
        assert session.authenticate().authenticated
        _, _, refreshed = await self._refresh(
            async_workos, _StaticJWKSClient(jwks_keys), token
        )
        assert refreshed.authenticated
        _assert_pyjwt_got_key_and_no_list_of_algorithms(decode, token, calls=2)

    @pytest.mark.parametrize("case", _REFUSED_TOKENS)
    async def test_async_session_authenticate_refuses_token_before_verification(
        self, async_workos, monkeypatch, case
    ):
        decode = MagicMock(side_effect=AssertionError("The SDK called jwt.decode"))
        monkeypatch.setattr(session_module.jwt, "decode", decode)
        jwks_keys, token = _REFUSED_TOKENS[case]
        session = self._session(async_workos, _StaticJWKSClient(jwks_keys), token)
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        decode.assert_not_called()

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

    async def _assert_invalid_jwt_from_authenticate_and_refresh(
        self, client, jwks_keys, token
    ):
        session = self._session(client, _StaticJWKSClient(jwks_keys), token)
        result = session.authenticate()
        assert isinstance(result, AuthenticateWithSessionCookieErrorResponse)
        assert result.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        session, original_sealed, refreshed = await self._refresh(
            client, _StaticJWKSClient(jwks_keys), token
        )
        assert isinstance(refreshed, RefreshWithSessionCookieErrorResponse)
        assert (
            refreshed.reason == AuthenticateWithSessionCookieFailureReason.INVALID_JWT
        )
        assert session.session_data == original_sealed

    @pytest.mark.filterwarnings("ignore::jwt.warnings.InsecureKeyLengthWarning")
    @pytest.mark.parametrize("case", _SMALL_RSA_KEY_TOKENS)
    async def test_async_session_rejects_token_when_rsa_key_is_too_small_for_hash(
        self, async_workos, case
    ):
        await self._assert_invalid_jwt_from_authenticate_and_refresh(
            async_workos, *_SMALL_RSA_KEY_TOKENS[case]
        )

    @pytest.mark.parametrize("error", _SIGNATURE_CHECK_ERRORS)
    async def test_async_session_rejects_token_when_signature_check_raises_other_error(
        self, async_workos, monkeypatch, error
    ):
        _raise_in_rsa_signature_check(monkeypatch, error)
        await self._assert_invalid_jwt_from_authenticate_and_refresh(
            async_workos, *_VALID_TOKENS["rs256"]
        )

    @pytest.mark.parametrize("case", _LONE_SURROGATE_TOKENS)
    async def test_async_session_rejects_token_that_pyjwt_cannot_encode(
        self, async_workos, case
    ):
        await self._assert_invalid_jwt_from_authenticate_and_refresh(
            async_workos, *_LONE_SURROGATE_TOKENS[case]
        )

    @pytest.mark.parametrize("error", _HEADER_READ_ERRORS)
    async def test_async_session_rejects_token_when_header_read_raises_other_error(
        self, async_workos, monkeypatch, error
    ):
        _raise_in_header_read(monkeypatch, error)
        await self._assert_invalid_jwt_from_authenticate_and_refresh(
            async_workos, *_VALID_TOKENS["rs256"]
        )

    async def test_async_session_get_logout_url_with_es256_token(self, async_workos):
        session = self._session(
            async_workos,
            _StaticJWKSClient([_KEYS.rsa_jwk, _KEYS.ec_jwk]),
            _KEYS.es256_token(),
        )
        assert "session_id=session_01" in await session.get_logout_url()

    async def test_async_session_refresh_does_not_block_event_loop_on_jwks(
        self, async_workos
    ):
        jwks = _WaitingJWKSClient(
            [_KEYS.rsa_jwk, _KEYS.ec_jwk], asyncio.get_running_loop()
        )
        _, _, result = await self._refresh(async_workos, jwks, _KEYS.es256_token())
        assert jwks.loop_ran
        assert isinstance(result, RefreshWithSessionCookieSuccessResponse)
        assert result.session_id == "session_01"

    async def test_async_session_get_logout_url_does_not_block_event_loop_on_jwks(
        self, async_workos
    ):
        jwks = _WaitingJWKSClient(
            [_KEYS.rsa_jwk, _KEYS.ec_jwk], asyncio.get_running_loop()
        )
        session = self._session(async_workos, jwks, _KEYS.es256_token())
        logout_url = await session.get_logout_url()
        assert jwks.loop_ran
        assert "session_id=session_01" in logout_url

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

    async def test_async_session_authenticate_jwks_error_returns_invalid_jwt(
        self, async_workos
    ):
        """A JWKS lookup failure maps to INVALID_JWT instead of raising."""
        private_key, _ = _generate_rsa_key_pair()
        token = _make_jwt(private_key)
        sealed = seal_data(
            {"access_token": token, "refresh_token": "rt", "user": {"id": "u1"}},
            COOKIE_PASSWORD,
        )
        session = AsyncSession(
            client=async_workos, session_data=sealed, cookie_password=COOKIE_PASSWORD
        )
        mock_jwks = MagicMock()
        mock_jwks.get_signing_key_from_jwt.side_effect = (
            pyjwt.exceptions.PyJWKClientError("Unable to find a signing key")
        )
        session.jwks = mock_jwks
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
