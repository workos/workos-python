# @oagen-ignore-file

"""AWS identity token provider for WorkOS workload identity federation.

``aws_sts(region)`` returns a callable that asks AWS STS
(``GetWebIdentityToken``) for a JWT representing the calling AWS identity, for
an audience. Pass it to
``workos.WorkloadIdentityCredentials(identity_token_provider=...)``, which
calls it with the audience of its client, ``urn:workos:client:<client_id>``.

The provider keeps no cache and does no retries; the WorkOS SDK retries the
call as part of the token exchange. One call is one STS request: the AWS SDK's
own retries are turned off on the provider's client.
"""

from __future__ import annotations

import urllib.parse
from typing import TYPE_CHECKING, Optional, Protocol

import boto3
import botocore.session
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ReadTimeoutError
from botocore.exceptions import ConnectionError as BotoConnectionError

if TYPE_CHECKING:
    from types_boto3_sts.client import STSClient

__all__ = ["AwsStsProviderError", "aws_sts"]

_SIGNING_ALGORITHM = "RS256"
# For connecting to STS, and for each wait for its response.
_TIMEOUT_SECONDS = 10.0
_GLOBAL_ENDPOINT_HOSTS = ("sts.amazonaws.com",)


class AwsStsProviderError(Exception):
    """AWS STS did not return a web identity token."""


class _Provider(Protocol):
    """What the factory returns: a callable that takes the audience."""

    def __call__(self, audience: str) -> str: ...


def _unreachable(exc: BotoCoreError, endpoint_url: str) -> AwsStsProviderError:
    """The error for a request that got no HTTP response, with the cause in words."""
    # botocore names only the URL it could not reach. It keeps the cause in
    # ``error``: a urllib3 error, raised from the operating system's own.
    cause: object = exc.kwargs.get("error")
    while isinstance(cause, BaseException) and cause.__cause__ is not None:
        cause = cause.__cause__
    reason = str(cause or "").strip()
    if not reason:
        reason = (
            "timed out" if isinstance(cause, TimeoutError) else "unknown network error"
        )
    # Of the URL, only the host and port are shown.
    host = urllib.parse.urlsplit(endpoint_url).netloc.rpartition("@")[2]
    return AwsStsProviderError(
        f"The AWS STS endpoint at {host} could not be reached: {reason}."
    )


def _create_sts_client(region: Optional[str]) -> "STSClient":
    """Build an STS client on the regional endpoint for ``region``.

    Credentials come from the AWS SDK's default chain. The region is the
    argument, else whatever boto3 resolves (``AWS_DEFAULT_REGION`` or the
    shared config file).
    """
    core_session = botocore.session.get_session()
    # GetWebIdentityToken is not served by the global endpoint. Force the
    # regional one even when AWS_STS_REGIONAL_ENDPOINTS=legacy is set.
    core_session.set_config_variable("sts_regional_endpoints", "regional")
    session = boto3.Session(botocore_session=core_session)
    resolved = region or session.region_name
    if not resolved:
        raise AwsStsProviderError(
            "No AWS region is configured. Pass region to aws_sts() or set "
            "AWS_DEFAULT_REGION; sts:GetWebIdentityToken needs a regional STS "
            "endpoint."
        )
    # One request per call, and a limit on it. The AWS SDK would retry a
    # throttled or failed request by itself, and waits 60 seconds by default.
    # These are set on this client only, so they win over AWS_MAX_ATTEMPTS and
    # the shared config file and change nothing for the rest of the process.
    config = Config(
        retries={"total_max_attempts": 1},
        connect_timeout=_TIMEOUT_SECONDS,
        read_timeout=_TIMEOUT_SECONDS,
    )
    # The stubs type every service's client; only the STS one is installed.
    client: STSClient = session.client("sts", region_name=resolved, config=config)  # pyright: ignore[reportUnknownMemberType]
    endpoint = client.meta.endpoint_url
    if any(endpoint.endswith(f"//{host}") for host in _GLOBAL_ENDPOINT_HOSTS):
        raise AwsStsProviderError(
            f"AWS region {resolved!r} resolves to the global STS endpoint; "
            "sts:GetWebIdentityToken needs a regional STS endpoint."
        )
    return client


def aws_sts(region: Optional[str] = None) -> _Provider:
    """Return a provider of AWS STS web identity tokens.

    The calling identity needs the ``sts:GetWebIdentityToken`` permission, and
    outbound identity federation must be enabled for the account.

    The provider takes the audience that the token is requested for.
    ``workos.WorkloadIdentityCredentials`` calls it with the audience of its
    client, ``urn:workos:client:<client_id>``, so you do not write the
    audience.

    Raises ``AwsStsProviderError`` here, not on first use, when no region can
    be resolved.
    """
    # Built once; the provider reuses it on every call.
    client = _create_sts_client(region)

    def provider(audience: str) -> str:
        if not audience:
            raise ValueError("audience is required")
        try:
            response = client.get_web_identity_token(
                Audience=[audience], SigningAlgorithm=_SIGNING_ALGORITHM
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code") or "UnknownError"
            raise AwsStsProviderError(
                f"sts:GetWebIdentityToken failed with {code}."
            ) from None
        except (BotoConnectionError, ReadTimeoutError) as exc:
            # No connection, or no answer. Any other failure of the AWS SDK
            # keeps the message below: its text can quote the request.
            raise _unreachable(exc, client.meta.endpoint_url) from None
        except BotoCoreError as exc:
            raise AwsStsProviderError(
                f"sts:GetWebIdentityToken failed with {type(exc).__name__}."
            ) from None
        token = response.get("WebIdentityToken")
        if not token:
            raise AwsStsProviderError("sts:GetWebIdentityToken returned no token.")
        return token

    return provider
