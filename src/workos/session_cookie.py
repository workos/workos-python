# @oagen-ignore-file
# This file is hand-maintained. The session cookie helpers are client-side
# logic. The OpenAPI spec does not describe them.

"""Helpers that keep one sealed session in more than one cookie.

A browser does not store a cookie that is larger than 4096 bytes. A sealed
session with a large access token, for example a token with many claims, can
be larger. The SDK does not read or write HTTP cookies. The application
does. These functions let the application keep one sealed session in more
than one cookie:

- ``split_session_cookie`` gives the cookies to write and the cookie names
  to delete.
- ``join_session_cookie`` gives the sealed session from the cookies of a
  request.
- ``session_cookie_names`` gives the names of all cookies of the session,
  for a logout.

The functions do no I/O. They need no client and no configuration. They do
not seal, unseal or verify a session. Use the functions of
``workos.session`` for that.

## The cookies of one session

The head cookie has the name that the application gives. If the sealed
session fits in one cookie, the head cookie holds the sealed session. The
functions do not change how the application stores such a session.

If the sealed session does not fit, the head cookie holds a marker of the
form ``chunks-N-T``. The chunk cookies ``name_0`` to ``name_{N-1}`` hold the
sealed session. ``N`` is the number of chunk cookies. ``T`` is the first 16
hexadecimal characters of the SHA-256 digest of the sealed session.

``join_session_cookie`` gives a value only if the digest of the value agrees
with ``T``. ``T`` is not a signature. ``join_session_cookie`` does not unseal
or verify the value. Give the value to a function of the SDK that verifies
the session. An example is ``user_management.authenticate_with_session_cookie``
of the client. That function unseals the session and verifies the signature
and the expiration of the access token.

## Example

This example is for Flask. ``request.cookies`` gives the cookie values and
the cookie names of the request. ``client`` is the ``WorkOSClient`` of the
application. ``cookie_password`` is the key of the sealed session.

```python
from flask import request

from workos.session_cookie import (
    join_session_cookie,
    session_cookie_names,
    split_session_cookie,
)

COOKIE_NAME = "wos_session"
COOKIE_ATTRIBUTES = {
    "path": "/",
    "secure": True,
    "httponly": True,
    "samesite": "Lax",
}
# This number is for Gunicorn with no proxy.
# Refer to "The number for max_total_size".
MAX_TOTAL_SIZE = 6000


def write_session(response, sealed_session):
    try:
        result = split_session_cookie(
            COOKIE_NAME, sealed_session, request.cookies, MAX_TOTAL_SIZE
        )
    except ValueError:
        # The session is too large. Write no session cookie. Refer to "Limits".
        delete_session(response)
        return
    for stale_name in result.stale_names:
        response.delete_cookie(stale_name, **COOKIE_ATTRIBUTES)
    for cookie_name, cookie_value in result.cookies:
        response.set_cookie(cookie_name, cookie_value, **COOKIE_ATTRIBUTES)


def read_session(client, cookie_password):
    sealed_session = join_session_cookie(COOKIE_NAME, request.cookies)
    if sealed_session is None:
        return None
    # This function verifies the access token of the session.
    result = client.user_management.authenticate_with_session_cookie(
        session_data=sealed_session, cookie_password=cookie_password
    )
    if not result.authenticated:
        return None
    return result


def delete_session(response):
    for cookie_name in session_cookie_names(COOKIE_NAME, request.cookies):
        response.delete_cookie(cookie_name, **COOKIE_ATTRIBUTES)
```

If the session is too large, ``write_session`` writes no session cookie and
deletes the cookies of the earlier session. ``read_session`` gives ``None``
if the request has no full session. It gives ``None`` also if the SDK does
not accept the access token, for example after its expiration.

## Limits

- The functions do not make the data smaller. The browser sends all cookies
  of the session in the ``Cookie`` request header. The server sends them in
  ``Set-Cookie`` response headers. A server or a proxy has limits for the
  size of these headers.
- A request above the limit of the server fails before the application runs.
  The application then cannot delete the cookies. Thus the application must
  give ``max_total_size``, and ``split_session_cookie`` refuses a session
  that is larger.
- Delete each cookie of ``stale_names`` in the same response that writes
  ``cookies``. This step is mandatory, for two reasons. The first reason is
  the size. The size check counts only the cookies that the application
  writes. If stale chunk cookies stay, the next ``Cookie`` header can be
  larger than the limit of the server. The second reason is the earlier
  session. Stale chunk cookies can hold a full copy of the earlier sealed
  session. If the browser later has a head cookie with the marker of that
  session, ``join_session_cookie`` gives the earlier session.
- If ``split_session_cookie`` raises ``ValueError`` for the size, write no
  session cookie. The browser then keeps the cookies of the earlier session,
  and ``join_session_cookie`` gives that earlier session on the next
  request. After a new sign-in, delete the cookies that
  ``session_cookie_names`` gives. The earlier session can be the session of
  a different user. In each other case, the application must make a
  decision. It can delete those cookies, and the user then signs in again.
  It can also keep the earlier session.
- The functions set no cookie attributes. Write each cookie of the session
  with the same attributes: Path, Domain, Secure, HttpOnly, SameSite and
  lifetime. Delete a stale cookie with the same Path and Domain. Set the
  Secure attribute in the deletion also. A browser does not delete a cookie
  whose name starts with ``__Host-`` or ``__Secure-`` if the deletion has no
  Secure attribute.
- The default of ``max_cookie_size`` is 4096 minus 160 bytes. The 160 bytes
  are for the attributes of one cookie. If the attributes are larger,
  decrease ``max_cookie_size`` by the difference.
- The functions accept a ``max_cookie_size`` above 4096. Do not give such a
  number. A browser does not store a cookie above 4096 bytes, and it gives
  no error.
- Use the same encoded form for the write and for the read of the cookies.
  The cookie functions of one framework do that. ``join_session_cookie``
  needs the decoded cookie values, as the framework gives them.
- Do not use other cookies with the names ``name_<digits>``.
- Two responses to requests that the browser sent at the same time can
  leave cookies of two sessions. ``join_session_cookie`` then gives one full
  session or ``None``. It never gives a mix of two sessions. If it gives
  ``None``, the user must sign in again.
- A browser can have two sets of session cookies with different Path or
  Domain attributes. It can then send the two sets in one request. The
  cookies mapping of the framework gives one value for each cookie name, as
  for a session in one cookie. ``join_session_cookie`` then gives one full
  session or ``None``.

## The number for max_total_size

The SDK cannot know the limits of the server of the application. Thus the
application gives ``max_total_size``. It is the smaller of these two
numbers:

- The request limit. Start with the limit of the server, and of each proxy,
  for the ``Cookie`` request header. Subtract the size of the other cookies
  that the browser sends. Subtract 2 bytes for the ``; `` between the
  session cookies and the other cookies. A limit can be for the full header
  line. Then subtract the 8 bytes of ``Cookie: `` and the 2 bytes of the
  line end also. If the limit is for all request headers, subtract the size
  of the other request headers also.
- The response limit. Start with the limit of the server, and of each proxy,
  for the response headers. Subtract the size of the other response headers.
  Subtract 174 bytes for each cookie of the session. The 174 bytes are the
  text ``Set-Cookie: ``, the line end and 160 bytes of attributes. Each
  stale cookie that the application deletes adds one more ``Set-Cookie``
  line. The cookies of the request decide the count of these lines.

Take each limit from the configuration of the server. The documentation of
the server version gives the name of the setting and its default. Do not
take the limit from a quick test on the same machine. Some servers accept a
larger request there than from a network.

Example for the request limit: Gunicorn 27.0 has the setting
``limit_request_field_size`` for the size of one request header. Its default
is 8190 bytes. The size includes the header name ``Cookie``, the 2 bytes
``: `` and the 2 bytes of the line end. Thus the value of the ``Cookie``
header can have 8180 bytes. For a larger header, Gunicorn gives the status
431, and the application does not run.

The example has ``MAX_TOTAL_SIZE = 6000``. This number is for Gunicorn 27.0
with the default of ``limit_request_field_size`` and no proxy. The other
cookies of the request can then have 2178 bytes.

Example for the response limit: Gunicorn 27.0 has no setting for the size
of the response headers. As a reverse proxy, nginx 1.31 reads the response
headers of the application into one buffer. The setting
``proxy_buffer_size`` gives the size of this buffer, and its default is one
memory page. If the response headers are larger than the buffer, nginx
gives the status 502.

A response that writes a sealed session of 5500 bytes in chunk cookies has
approximately 5900 bytes of headers. If the buffer of the proxy is smaller,
increase ``proxy_buffer_size`` before the application writes chunk cookies.
The number 6000 of the example is too large for a proxy with a buffer of
4096 bytes.

``max_total_size`` is a limit for the sizes of all cookies of the session
and 2 bytes for the ``; `` between two cookies. The size of a cookie is the
size of its name, one byte for ``=`` and the size of its value. A byte that
is not an ASCII letter, a digit, ``-``, ``_`` or ``.`` counts as 3 bytes. A
framework can write such a byte in the percent-encoded form, which has 3
bytes. Thus the size is an upper limit of the bytes that the browser sends.

Do not increase ``max_total_size`` to compensate.

## Deploy sequence

An application with more than one instance must deploy in two steps:

1. Deploy a version that reads the session with ``join_session_cookie`` and
   that writes the session in one cookie, as before. When this version
   writes the session, it also deletes each other name that
   ``session_cookie_names`` gives. For a logout, it deletes each name that
   ``session_cookie_names`` gives.
2. When each instance runs that version, deploy the version that writes the
   session with ``split_session_cookie``.

An instance of an older version cannot read a session in chunk cookies. It
reads the marker as the sealed session, and the unseal function fails.

## Rollback

A version that does not use these functions writes the head cookie and
leaves the chunk cookies. The ``Cookie`` header can then be larger than the
limit of the server. Roll back only to the version of step 1, because that
version deletes the chunk cookies.
"""

from __future__ import annotations

import hashlib
import hmac
from collections import abc
from dataclasses import dataclass
from http.cookies import BaseCookie
from typing import (
    Any,
    FrozenSet,
    Iterable,
    List,
    Mapping,
    Optional,
    Tuple,
    cast,
)

__all__ = [
    "DEFAULT_MAX_COOKIE_SIZE",
    "SplitSessionCookieResult",
    "join_session_cookie",
    "session_cookie_names",
    "split_session_cookie",
]

DEFAULT_MAX_COOKIE_SIZE = 3936
"""The default of ``max_cookie_size``: 4096 minus 160 bytes.

A browser does not store a cookie above 4096 bytes. The 160 bytes are for
the attributes of the cookie.
"""

_MAX_CHUNKS = 999
_SEPARATOR = "_"
_MARKER_PREFIX = "chunks-"
_TAG_LENGTH = 16

_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_DIGITS = frozenset("0123456789")
_TAG_CHARACTERS = frozenset("0123456789abcdef")
# A character of this set counts as 1 byte. Each other character counts as 3
# bytes, which is the size of its percent-encoded form.
_LIGHT_CHARACTERS = frozenset(_LETTERS + "0123456789-_.")
# The cookie-name characters of RFC 6265 without "$" and "%". Some cookie
# readers change these two characters.
_NAME_CHARACTERS = frozenset(_LETTERS + "0123456789!#&'*+-.^_`|~")
# The cookie-value characters of RFC 6265: printable ASCII without the
# space, the double quote, the comma, the semicolon and the backslash.
_VALUE_CHARACTERS = frozenset(
    chr(code) for code in range(0x21, 0x7F) if chr(code) not in '",;\\'
)


@dataclass(slots=True)
class SplitSessionCookieResult:
    """The result of ``split_session_cookie``."""

    cookies: List[Tuple[str, str]]
    """The cookies to write: (cookie name, cookie value) pairs. The head
    cookie is the last pair."""
    stale_names: List[str]
    """The cookie names of the request that the application must delete."""


def _is_ascii_digits(text: str) -> bool:
    """True if ``text`` has one or more characters, and each is ``0`` to ``9``."""
    return text != "" and all(character in _DIGITS for character in text)


def _weight(text: str) -> int:
    """The largest number of bytes that ``text`` can have in a cookie."""
    light = sum(1 for character in text if character in _LIGHT_CHARACTERS)
    return 3 * len(text) - 2 * light


def _tag(data: bytes) -> str:
    """The first 16 hexadecimal characters of the SHA-256 digest of ``data``."""
    return hashlib.sha256(data).hexdigest()[:_TAG_LENGTH]


def _parse_marker(text: str) -> Optional[Tuple[int, str]]:
    """The chunk count and the tag of the marker ``chunks-N-T``, or None.

    The test is exact. ``N`` has 1 to 3 ASCII digits, and its first digit is
    not ``0``. ``T`` has 16 characters of ``0`` to ``9`` and ``a`` to ``f``.
    Each other text is a plain value.
    """
    if not text.startswith(_MARKER_PREFIX):
        return None
    count, separator, tag = text[len(_MARKER_PREFIX) :].partition("-")
    if separator != "-" or not 1 <= len(count) <= 3:
        return None
    if not _is_ascii_digits(count) or count[0] == "0":
        return None
    if len(tag) != _TAG_LENGTH:
        return None
    if any(character not in _TAG_CHARACTERS for character in tag):
        return None
    return int(count), tag


def _check_name(name: object) -> str:
    if not isinstance(name, str):
        raise TypeError("name must be a str")
    if name == "":
        raise ValueError("name must not be empty")
    if any(character not in _NAME_CHARACTERS for character in name):
        raise ValueError("name has a character that is not valid in a cookie name")
    return name


def _check_value(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("value must be a str")
    if value == "":
        raise ValueError("value must not be empty")
    if any(character not in _VALUE_CHARACTERS for character in value):
        raise ValueError("value has a character that is not valid in a cookie value")
    if _parse_marker(value) is not None:
        raise ValueError("value must not have the form of the marker chunks-N-T")
    return value


def _check_size(size: object, label: str) -> int:
    # bool is a subclass of int. A boolean is not a size.
    if isinstance(size, bool) or not isinstance(size, int):
        raise TypeError(f"{label} must be an int")
    return size


def _read_names(existing_names: object) -> List[object]:
    """The elements of ``existing_names``. A mapping gives its keys.

    The function reads ``existing_names`` one time, thus an iterator is
    permitted.
    """
    if existing_names is None or isinstance(
        existing_names, (str, bytes, bytearray, memoryview)
    ):
        raise TypeError(
            "existing_names must be an iterable of cookie names, for example "
            "the cookies mapping of the request"
        )
    try:
        iterator = iter(cast(Iterable[object], existing_names))
    except TypeError:
        raise TypeError("existing_names must be an iterable of cookie names") from None
    elements = list(iterator)
    for element in elements:
        if isinstance(element, tuple):
            # The usual cause is cookies.items() in place of cookies.
            raise TypeError(
                "existing_names must hold cookie names, not (name, value) pairs"
            )
    return elements


def _is_session_cookie_name(name: str, candidate: object) -> bool:
    """True for ``name``, and for ``name_`` and then one or more ASCII digits."""
    if not isinstance(candidate, str):
        return False
    if candidate == name:
        return True
    prefix = name + _SEPARATOR
    return candidate.startswith(prefix) and _is_ascii_digits(candidate[len(prefix) :])


def _session_names(
    name: str, elements: Iterable[object], written: FrozenSet[str]
) -> List[str]:
    """The session cookie names in ``elements`` that are not in ``written``.

    The result keeps the sequence of ``elements`` and has each name one time.
    """
    names: List[str] = []
    seen = set(written)
    for element in elements:
        if _is_session_cookie_name(name, element):
            candidate = cast(str, element)
            if candidate not in seen:
                seen.add(candidate)
                names.append(candidate)
    return names


def _chunk_cookies(
    name: str, value: str, max_cookie_size: int
) -> List[Tuple[str, str]]:
    """The chunk cookies ``name_0``, ``name_1`` and so on for ``value``."""
    cookies: List[Tuple[str, str]] = []
    position = 0
    while position < len(value):
        index = len(cookies)
        if index >= _MAX_CHUNKS:
            raise ValueError(f"value needs more than {_MAX_CHUNKS} chunk cookies")
        chunk_name = f"{name}{_SEPARATOR}{index}"
        capacity = max_cookie_size - _weight(chunk_name) - 1
        used = 0
        end = position
        while end < len(value):
            step = 1 if value[end] in _LIGHT_CHARACTERS else 3
            if used + step > capacity:
                break
            used += step
            end += 1
        if end == position:
            raise ValueError("max_cookie_size is too small for a chunk cookie")
        cookies.append((chunk_name, value[position:end]))
        position = end
    return cookies


def _total_size(cookies: List[Tuple[str, str]]) -> int:
    """The size of all cookies in one ``Cookie`` header, with ``; `` between them."""
    sizes = sum(
        _weight(cookie_name) + 1 + _weight(cookie_value)
        for cookie_name, cookie_value in cookies
    )
    return sizes + 2 * (len(cookies) - 1)


def split_session_cookie(
    name: str,
    value: str,
    existing_names: Iterable[str],
    max_total_size: int,
    max_cookie_size: int = DEFAULT_MAX_COOKIE_SIZE,
) -> SplitSessionCookieResult:
    """Give the cookies to write for one sealed session.

    If the session fits in one cookie, the result has one cookie with the
    name ``name`` and the value ``value``. If the session does not fit, the
    result has the chunk cookies ``name_0``, ``name_1`` and so on. The head
    cookie ``name`` with the marker ``chunks-N-T`` is then the last cookie
    of the result.

    Write each cookie of ``cookies`` with the same attributes. Delete each
    cookie of ``stale_names`` in the same response. The module documentation
    gives the limits of this function and the deploy sequence. The function
    ``write_session`` of the module documentation is an example for Flask.

    Args:
        name: The cookie name that the application uses for the sealed
            session. It must not be empty. Each character must be a
            cookie-name character of RFC 6265, but not ``$`` or ``%``.
        value: The sealed session, as a seal function of ``workos.session``
            gives it. It must not be empty. Each character must be a
            cookie-value character of RFC 6265. The value must not be a
            marker ``chunks-N-T``.
        existing_names: The cookie names of the current request. A mapping
            gives its keys, thus the cookies mapping of the request is
            permitted. The function ignores an element that is not a str.
        max_total_size: The largest size in bytes that all cookies of the
            session can have together in the ``Cookie`` header. The module
            documentation tells how to find this number.
        max_cookie_size: The largest size in bytes of one cookie: its name,
            ``=`` and its value.

    Returns:
        The cookies to write and the cookie names to delete.

    Raises:
        ValueError: One of these conditions is true:

            - ``name`` or ``value`` is not valid.
            - The cookies are larger than ``max_total_size``.
            - ``max_cookie_size`` is too small for the head cookie or for a
              chunk cookie.
            - The session needs more than 999 chunk cookies.

            The function then gives no cookie to write.
        TypeError: An argument has an incorrect type. A size must be an
            int. ``existing_names`` must not be ``None`` or a str, and it
            must not hold a tuple.
    """
    checked_name = _check_name(name)
    checked_value = _check_value(value)
    total_limit = _check_size(max_total_size, "max_total_size")
    cookie_limit = _check_size(max_cookie_size, "max_cookie_size")
    elements = _read_names(existing_names)

    head_size = _weight(checked_name) + 1
    if head_size + _weight(checked_value) <= cookie_limit:
        cookies = [(checked_name, checked_value)]
    else:
        cookies = _chunk_cookies(checked_name, checked_value, cookie_limit)
        tag = _tag(checked_value.encode("ascii"))
        marker = f"{_MARKER_PREFIX}{len(cookies)}-{tag}"
        if head_size + _weight(marker) > cookie_limit:
            raise ValueError("max_cookie_size is too small for the head cookie")
        cookies.append((checked_name, marker))

    total_size = _total_size(cookies)
    if total_size > total_limit:
        raise ValueError(
            f"the session cookies have a size of {total_size} bytes, which is "
            f"larger than max_total_size ({total_limit})"
        )
    written = frozenset(cookie_name for cookie_name, _ in cookies)
    return SplitSessionCookieResult(
        cookies=cookies,
        stale_names=_session_names(checked_name, elements, written),
    )


def _check_cookies(cookies: object) -> Mapping[Any, Any]:
    if not isinstance(cookies, abc.Mapping):
        raise TypeError("cookies must be a mapping from cookie name to cookie value")
    if isinstance(cookies, BaseCookie):
        raise TypeError(
            "cookies must not be an http.cookies.BaseCookie, because its "
            "values are not strings"
        )
    return cast(Mapping[Any, Any], cookies)


def _read_cookie(cookies: Mapping[Any, Any], cookie_name: str) -> Optional[str]:
    """The value of one cookie, or None.

    The result is None for a cookie that is absent, for an empty value and
    for a value that is not a str.
    """
    found = cookies.get(cookie_name)
    if isinstance(found, str) and found != "":
        return found
    return None


def join_session_cookie(name: str, cookies: Mapping[str, str]) -> Optional[str]:
    """Give the sealed session from the cookies of a request.

    The function reads the head cookie ``name``. If its value is not a
    marker, that value is the result. If its value is the marker
    ``chunks-N-T``, the function reads the chunk cookies ``name_0`` to
    ``name_{N-1}`` and puts their values together. The result is ``None`` if
    a chunk cookie is absent, or if the digest of the values does not agree
    with ``T``. The result is ``None`` also if the head cookie is absent.

    A str with a surrogate code point has no UTF-8 form, and thus no digest.
    If the chunk values have such a code point, the result is ``None``.

    The content of ``cookies`` comes from the browser. The function raises
    no error for it. The function does not unseal or verify the result. Give
    the result to a function of the SDK that verifies the session. The
    function ``read_session`` of the module documentation is an example for
    Flask.

    Args:
        name: The cookie name that the application uses for the sealed
            session.
        cookies: The mapping from cookie name to cookie value of the current
            request, for example ``request.cookies`` of Flask and Starlette
            and ``request.COOKIES`` of Django. A value that is not a str is
            the same as an absent cookie.

    Returns:
        The sealed session, or ``None`` if the request has no full session.

    Raises:
        ValueError: ``name`` is not valid.
        TypeError: ``name`` is not a str, or ``cookies`` is not a mapping
            from cookie name to cookie value. ``None`` and an
            ``http.cookies.BaseCookie`` are not such a mapping.
    """
    checked_name = _check_name(name)
    jar = _check_cookies(cookies)
    head = _read_cookie(jar, checked_name)
    if head is None:
        return None
    marker = _parse_marker(head)
    if marker is None:
        return head
    count, tag = marker
    parts: List[str] = []
    for index in range(count):
        part = _read_cookie(jar, f"{checked_name}{_SEPARATOR}{index}")
        if part is None:
            return None
        parts.append(part)
    joined = "".join(parts)
    try:
        data = joined.encode("utf-8")
    except UnicodeEncodeError:
        # A str with a surrogate code point has no UTF-8 form.
        return None
    if not hmac.compare_digest(_tag(data), tag):
        return None
    return joined


def session_cookie_names(name: str, existing_names: Iterable[str]) -> List[str]:
    """Give the names of all cookies of the session, for a logout.

    A cookie of the session has the name ``name``, or ``name_`` and then one
    or more ASCII digits. The result keeps the sequence of
    ``existing_names`` and has each name one time. The function
    ``delete_session`` of the module documentation is an example for Flask.

    Args:
        name: The cookie name that the application uses for the sealed
            session.
        existing_names: The cookie names of the current request. A mapping
            gives its keys, thus the cookies mapping of the request is
            permitted. The function ignores an element that is not a str.

    Returns:
        The cookie names to delete.

    Raises:
        ValueError: ``name`` is not valid.
        TypeError: ``name`` is not a str, ``existing_names`` is ``None``, a
            str or not iterable, or an element of ``existing_names`` is a
            tuple.
    """
    checked_name = _check_name(name)
    return _session_names(checked_name, _read_names(existing_names), frozenset())
