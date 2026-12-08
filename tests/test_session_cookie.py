# @oagen-ignore-file
"""Tests of the session cookie helpers in ``workos.session_cookie``."""

from __future__ import annotations

import hashlib
import inspect
import json
import random
import re
import string
import traceback
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from http.cookies import SimpleCookie
from pathlib import Path
from types import MappingProxyType
from typing import (
    Any,
    Callable,
    Dict,
    Iterator,
    List,
    Mapping,
    Optional,
    Set,
    Tuple,
)

import pytest
from cryptography.fernet import Fernet, InvalidToken

from workos import session_cookie
from workos.session import seal_data, seal_session_from_auth_response, unseal_data
from workos.session_cookie import (
    DEFAULT_MAX_COOKIE_SIZE,
    SplitSessionCookieResult,
    join_session_cookie,
    session_cookie_names,
    split_session_cookie,
)

# ---------------------------------------------------------------------------
# The case table
# ---------------------------------------------------------------------------

CASES: List[Dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures" / "session_cookie_cases.json").read_text(
        encoding="ascii"
    )
)

_CASE_MEMBERS = {"id", "fn", "in", "scenario", "expect", "error", "python_error"}
_ERRORS = {"TypeError": TypeError, "ValueError": ValueError}


def _text(spec: Any) -> Any:
    """The text of a string spec. Each other value stays as it is.

    A JSON string is the literal text. ``{"repeat", "bytes", "offset"}`` is
    a text of ``bytes`` characters: character ``i`` is
    ``repeat[(offset + i) % len(repeat)]``. ``{"utf16": [...]}`` is the text
    with these UTF-16 code units. A surrogate with no pair stays in the text.
    """
    if isinstance(spec, dict) and "repeat" in spec:
        unit = spec["repeat"]
        offset = spec.get("offset", 0)
        return "".join(
            unit[(offset + index) % len(unit)] for index in range(spec["bytes"])
        )
    if _is_utf16_spec(spec):
        data = b"".join(unit.to_bytes(2, "little") for unit in spec["utf16"])
        return data.decode("utf-16-le", "surrogatepass")
    return spec


def _is_utf16_spec(spec: Any) -> bool:
    return isinstance(spec, dict) and set(spec) == {"utf16"}


class _IndexOnly:
    """An object that has only the index operation. It is not a mapping."""

    def __init__(self, data: Dict[str, Any]) -> None:
        self._data = dict(data)

    def __getitem__(self, key: str) -> Any:
        return self._data[key]


class _NotAMapping(_IndexOnly):
    """An object that has the methods of a dict but is not a mapping."""

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def keys(self) -> Any:
        return self._data.keys()

    def __contains__(self, key: str) -> bool:
        return key in self._data


def _simple_cookie(raw: Dict[str, Any]) -> SimpleCookie:
    jar = SimpleCookie()
    for key, value in raw.items():
        jar[key] = _text(value)
    return jar


def _existing_names(inputs: Dict[str, Any]) -> Any:
    """The ``existing_names`` argument of a case."""
    raw = inputs["existing_names"]
    container = inputs.get("container")
    if container == "python_base_cookie":
        return _simple_cookie(raw)
    if container == "python_keys_view":
        return dict(raw).keys()
    if container == "python_iterator":
        return iter(list(raw))
    assert container is None, f"unknown container: {container}"
    if isinstance(raw, list):
        # An element can be a {"utf16": [...]} string spec. Each other element
        # stays as it is, also if it is not a string.
        return [_text(item) if _is_utf16_spec(item) else item for item in raw]
    return raw


def _cookies(inputs: Dict[str, Any]) -> Any:
    """The ``cookies`` argument of a case."""
    raw = inputs["cookies"]
    container = inputs.get("container")
    if container == "python_base_cookie":
        return _simple_cookie(raw)
    if container == "index_object":
        return _IndexOnly({key: _text(value) for key, value in raw.items()})
    assert container is None, f"unknown container: {container}"
    if isinstance(raw, dict):
        return {key: _text(value) for key, value in raw.items()}
    return raw


def _split(body: Dict[str, Any], existing_names: Any) -> SplitSessionCookieResult:
    """Call ``split_session_cookie`` with the arguments of a case.

    If the case has no ``max_cookie_size``, the call does not give that
    argument, and the function uses its default.
    """
    arguments = [
        body["name"],
        _text(body["value"]),
        existing_names,
        body["max_total_size"],
    ]
    if "max_cookie_size" in body:
        arguments.append(body["max_cookie_size"])
    return split_session_cookie(*arguments)


def _expected_cookies(pairs: List[List[Any]]) -> List[Tuple[str, str]]:
    return [(cookie_name, _text(cookie_value)) for cookie_name, cookie_value in pairs]


def _assert_error(case: Dict[str, Any], call: Callable[[], Any]) -> None:
    """The call must raise exactly the error class of the case."""
    assert case["error"] == "invalid_argument"
    with pytest.raises((TypeError, ValueError)) as caught:
        call()
    assert type(caught.value) is _ERRORS[case["python_error"]]


def _cases(function: str) -> List[Any]:
    return [
        pytest.param(case, id=case["id"]) for case in CASES if case["fn"] == function
    ]


def test_the_case_table_is_complete() -> None:
    identifiers = [case["id"] for case in CASES]
    assert len(set(identifiers)) == len(identifiers)
    counts = {
        function: sum(1 for case in CASES if case["fn"] == function)
        for function in ("split", "join", "names", "scenario")
    }
    assert counts == {"split": 647, "join": 525, "names": 137, "scenario": 42}
    assert sum(counts.values()) == len(CASES)
    for case in CASES:
        # A member that the tests do not know is a failure, not a skip.
        assert set(case) <= _CASE_MEMBERS, case["id"]
        assert ("error" in case) != ("expect" in case), case["id"]


@pytest.mark.parametrize("case", _cases("split"))
def test_split_case(case: Dict[str, Any]) -> None:
    inputs = case["in"]
    existing_names = _existing_names(inputs)
    if "error" in case:
        _assert_error(case, lambda: _split(inputs, existing_names))
        return
    result = _split(inputs, existing_names)
    assert result.cookies == _expected_cookies(case["expect"]["cookies"])
    assert result.stale_names == case["expect"]["stale_names"]


@pytest.mark.parametrize("case", _cases("join"))
def test_join_case(case: Dict[str, Any]) -> None:
    inputs = case["in"]
    cookies = _cookies(inputs)
    if "error" in case:
        _assert_error(case, lambda: join_session_cookie(inputs["name"], cookies))
        return
    result = join_session_cookie(inputs["name"], cookies)
    expected = _text(case["expect"])
    if expected is None:
        assert result is None
    else:
        assert result == expected


@pytest.mark.parametrize("case", _cases("names"))
def test_names_case(case: Dict[str, Any]) -> None:
    inputs = case["in"]
    existing_names = _existing_names(inputs)
    if "error" in case:
        _assert_error(
            case, lambda: session_cookie_names(inputs["name"], existing_names)
        )
        return
    assert session_cookie_names(inputs["name"], existing_names) == case["expect"]


@pytest.mark.parametrize("case", _cases("scenario"))
def test_scenario_case(case: Dict[str, Any]) -> None:
    body = case["scenario"]
    expect = case["expect"]
    name = body["name"]
    start = {cookie_name: _text(value) for cookie_name, value in body["jar"]}
    value = _text(body["value"])
    assert _text(expect["join"]) == value

    # Step 1: the session of the request before the write.
    assert join_session_cookie(name, dict(start)) == _text(expect["join_before"])

    # Step 2: the write.
    result = _split(body, [cookie_name for cookie_name, _ in body["jar"]])
    assert result.cookies == _expected_cookies(expect["cookies"])
    assert result.stale_names == expect["stale_names"]

    # Step 3: the browser sets the cookies and deletes no cookie.
    jar_without_delete = {**start, **dict(result.cookies)}
    assert jar_without_delete == _texts(expect["jar_without_delete"])
    assert join_session_cookie(name, jar_without_delete) == value

    # Step 4: the browser deletes the stale names and sets the cookies.
    jar_with_delete = {
        cookie_name: cookie_value
        for cookie_name, cookie_value in start.items()
        if cookie_name not in result.stale_names
    }
    jar_with_delete.update(result.cookies)
    assert jar_with_delete == _texts(expect["jar_with_delete"])
    assert join_session_cookie(name, jar_with_delete) == value

    # Step 5: only the written cookies are cookies of the session.
    assert set(session_cookie_names(name, list(jar_with_delete))) == {
        cookie_name for cookie_name, _ in result.cookies
    }

    # Step 6: the logout.
    for jar in (jar_without_delete, jar_with_delete):
        deleted = session_cookie_names(name, list(jar))
        after = {
            cookie_name: cookie_value
            for cookie_name, cookie_value in jar.items()
            if cookie_name not in deleted
        }
        assert after == _texts(expect["jar_after_logout"])
        assert join_session_cookie(name, after) is None


def _texts(mapping: Dict[str, Any]) -> Dict[str, Any]:
    return {key: _text(value) for key, value in mapping.items()}


# ---------------------------------------------------------------------------
# Properties, with a deterministic generator
# ---------------------------------------------------------------------------
#
# P1 to P6 are for each input for which split gives a result.
#
# P1: join gives the value that split got.
# P2: if the stale cookies stay, join gives the new value. It gives no
#     earlier session.
# P3: after the deletion of the stale names, the cookies of the session are
#     exactly the written cookies. The other cookies stay as they are.
# P4: each cookie obeys max_cookie_size, and all cookies together obey
#     max_total_size.
# P5: a session that fits stays in one cookie with the name and the value.
# P6: after the logout, join gives None.
# P7: join raises no error and does no unnecessary work for hostile cookies.
# P8: chunk cookies with no head cookie give None. A head cookie with a plain
#     value and old chunk cookies give the plain value.
# P9: a name with characters that are special in a regular expression is
#     plain text.
# P10: join gives a value only if the head cookie has the tag of that value.

_SEED = 3936
_SCENARIO_COUNT = 400

_LIGHT_ALPHABET = string.ascii_letters + string.digits + "-_."
_HEAVY_ALPHABET = "!#$%&'()*+/:<=>?@[]^`{|}~"
_NAME_ALPHABET = string.ascii_letters + string.digits + "!#&'*+-.^_`|~"
_NOT_LIGHT = re.compile(r"[^A-Za-z0-9._-]")
_MARKER = re.compile(r"chunks-([1-9][0-9]{0,2})-([0-9a-f]{16})", re.ASCII)


def _tag(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _encoded_size(text: str) -> int:
    """The size of the percent-encoded form of ``text``.

    Only ASCII letters, digits, ``-``, ``_`` and ``.`` stay as they are.
    """
    return len(_NOT_LIGHT.sub("%XX", text))


def _cookie_size(cookie_name: str, cookie_value: str) -> int:
    return _encoded_size(cookie_name) + 1 + _encoded_size(cookie_value)


def _total_size(cookies: List[Tuple[str, str]]) -> int:
    sizes = sum(_cookie_size(cookie_name, value) for cookie_name, value in cookies)
    return sizes + 2 * (len(cookies) - 1)


def _is_session_name(name: str, candidate: str) -> bool:
    if candidate == name:
        return True
    if not candidate.startswith(name + "_"):
        return False
    suffix = candidate[len(name) + 1 :]
    return suffix != "" and set(suffix) <= set("0123456789")


def _random_name(rng: random.Random) -> str:
    return "".join(rng.choice(_NAME_ALPHABET) for _ in range(rng.randrange(1, 9)))


def _random_value(rng: random.Random, length: int) -> str:
    heavy_share = rng.choice((0.0, 0.0, 0.05, 0.3, 1.0))
    return "".join(
        rng.choice(_HEAVY_ALPHABET if rng.random() < heavy_share else _LIGHT_ALPHABET)
        for _ in range(length)
    )


def _pieces(rng: random.Random, text: str) -> List[str]:
    """``text`` in 1 to 6 parts that are not empty."""
    count = min(len(text), rng.randrange(1, 7))
    cuts = sorted(rng.sample(range(1, len(text)), count - 1))
    return [text[start:end] for start, end in zip([0] + cuts, cuts + [len(text)])]


def _decoys(name: str) -> List[str]:
    """Cookie names that look like cookies of the session but are not."""
    candidates = [
        "theme",
        "x" + name,
        name + "x",
        name + "_",
        name + "_x",
        name + "_1x",
        name + "_1_2",
        name + "_-1",
        name + ".0",
        name + "_\u0661",
        name + "_\uff11",
        name.swapcase() + "_0",
    ]
    return [
        candidate for candidate in candidates if not _is_session_name(name, candidate)
    ]


def _random_jar(rng: random.Random, name: str) -> Dict[str, str]:
    """The cookies of a request before the write, in one of seven forms."""
    jar: Dict[str, str] = {}
    form = rng.randrange(7)
    if form == 1:
        # An earlier session in one cookie.
        jar[name] = _random_value(rng, rng.randrange(1, 60))
    elif form in (2, 3):
        # An earlier session in chunk cookies.
        earlier = _random_value(rng, rng.randrange(30, 300))
        parts = _pieces(rng, earlier)
        jar[name] = f"chunks-{len(parts)}-{_tag(earlier)}"
        for index, part in enumerate(parts):
            jar[f"{name}_{index}"] = part
        if form == 3:
            # More chunk cookies than the marker names.
            for index in range(len(parts), len(parts) + rng.randrange(1, 5)):
                jar[f"{name}_{index}"] = _random_value(rng, 9)
    elif form == 4:
        # A marker of a different session, and too few chunk cookies.
        jar[name] = f"chunks-{rng.randrange(2, 30)}-{_tag(_random_value(rng, 20))}"
        jar[f"{name}_0"] = _random_value(rng, 10)
    elif form == 5:
        # Chunk cookies with no head cookie.
        for index in rng.sample(range(1200), rng.randrange(1, 6)):
            jar[f"{name}_{index}"] = _random_value(rng, 8)
    elif form == 6:
        # Names with zeros at the start.
        jar[name] = _random_value(rng, 12)
        for suffix in ("00", "01", "007", "0999"):
            jar[f"{name}_{suffix}"] = _random_value(rng, 5)
    for decoy in _decoys(name):
        if rng.random() < 0.5:
            jar[decoy] = _random_value(rng, 6)
    items = list(jar.items())
    rng.shuffle(items)
    return dict(items)


@dataclass
class _Scenario:
    name: str
    value: str
    jar: Dict[str, str]
    max_cookie_size: int
    result: SplitSessionCookieResult

    @property
    def fits(self) -> bool:
        return _cookie_size(self.name, self.value) <= self.max_cookie_size

    @property
    def jar_without_delete(self) -> Dict[str, str]:
        return {**self.jar, **dict(self.result.cookies)}

    @property
    def jar_with_delete(self) -> Dict[str, str]:
        jar = {
            cookie_name: cookie_value
            for cookie_name, cookie_value in self.jar.items()
            if cookie_name not in self.result.stale_names
        }
        jar.update(self.result.cookies)
        return jar


def _make_scenarios() -> List[_Scenario]:
    rng = random.Random(_SEED)
    scenarios: List[_Scenario] = []
    for index in range(_SCENARIO_COUNT):
        name = _random_name(rng)
        if index % 4 == 0:
            max_cookie_size = DEFAULT_MAX_COOKIE_SIZE
            value = _random_value(rng, rng.randrange(1, 12000))
        else:
            # The head cookie with a marker of 27 bytes always fits.
            max_cookie_size = _encoded_size(name) + rng.randrange(28, 90)
            value = _random_value(rng, rng.randrange(1, 400))
        jar = _random_jar(rng, name)
        if max_cookie_size == DEFAULT_MAX_COOKIE_SIZE and index % 8 == 0:
            result = split_session_cookie(name, value, jar, 1_000_000)
        else:
            result = split_session_cookie(name, value, jar, 1_000_000, max_cookie_size)
        scenarios.append(_Scenario(name, value, jar, max_cookie_size, result))
    return scenarios


@pytest.fixture(scope="module")
def scenarios() -> List[_Scenario]:
    made = _make_scenarios()
    # The generator must give sessions in one cookie and sessions in chunks.
    assert sum(1 for scenario in made if scenario.fits) >= 40
    assert sum(1 for scenario in made if not scenario.fits) >= 200
    return made


def test_p1_join_gives_the_value_that_split_got(scenarios: List[_Scenario]) -> None:
    for scenario in scenarios:
        cookies = dict(scenario.result.cookies)
        assert len(cookies) == len(scenario.result.cookies)
        assert join_session_cookie(scenario.name, cookies) == scenario.value


def test_p2_join_gives_no_earlier_session_if_stale_cookies_stay(
    scenarios: List[_Scenario],
) -> None:
    for scenario in scenarios:
        jar = scenario.jar_without_delete
        assert join_session_cookie(scenario.name, jar) == scenario.value


def test_p3_the_deletion_of_stale_names_leaves_only_the_written_cookies(
    scenarios: List[_Scenario],
) -> None:
    for scenario in scenarios:
        name = scenario.name
        written = [cookie_name for cookie_name, _ in scenario.result.cookies]
        stale = scenario.result.stale_names
        # The stale names are the cookies of the session that split does not write.
        assert stale == [
            cookie_name
            for cookie_name in scenario.jar
            if _is_session_name(name, cookie_name) and cookie_name not in written
        ]
        jar = scenario.jar_with_delete
        assert {n for n in jar if _is_session_name(name, n)} == set(written)
        assert set(session_cookie_names(name, jar)) == set(written)
        assert join_session_cookie(name, jar) == scenario.value
        # The other cookies stay as they are.
        others = {n: v for n, v in jar.items() if not _is_session_name(name, n)}
        assert others == {
            n: v for n, v in scenario.jar.items() if not _is_session_name(name, n)
        }


def test_p4_each_cookie_and_all_cookies_together_obey_the_sizes(
    scenarios: List[_Scenario],
) -> None:
    for scenario in scenarios:
        cookies = scenario.result.cookies
        for cookie_name, cookie_value in cookies:
            assert _cookie_size(cookie_name, cookie_value) <= scenario.max_cookie_size
        total = _total_size(cookies)
        arguments = (scenario.name, scenario.value, scenario.jar)
        # The smallest max_total_size that split accepts is exactly the total size.
        exact = split_session_cookie(*arguments, total, scenario.max_cookie_size)
        assert exact == scenario.result
        with pytest.raises(ValueError):
            split_session_cookie(*arguments, total - 1, scenario.max_cookie_size)


def test_p4_each_chunk_is_the_longest_that_fits(scenarios: List[_Scenario]) -> None:
    for scenario in scenarios:
        if scenario.fits:
            continue
        chunks = scenario.result.cookies[:-1]
        assert "".join(chunk_value for _, chunk_value in chunks) == scenario.value
        position = 0
        for index, (chunk_name, chunk_value) in enumerate(chunks):
            assert chunk_name == f"{scenario.name}_{index}"
            assert chunk_value != ""
            position += len(chunk_value)
            if position < len(scenario.value):
                longer = chunk_value + scenario.value[position]
                assert _cookie_size(chunk_name, longer) > scenario.max_cookie_size


def test_p5_a_session_that_fits_stays_in_one_cookie(
    scenarios: List[_Scenario],
) -> None:
    for scenario in scenarios:
        cookies = scenario.result.cookies
        if scenario.fits:
            assert cookies == [(scenario.name, scenario.value)]
        else:
            head_name, head_value = cookies[-1]
            assert head_name == scenario.name
            assert head_value == f"chunks-{len(cookies) - 1}-{_tag(scenario.value)}"
            assert len(cookies) >= 3


def test_p6_join_gives_none_after_the_logout(scenarios: List[_Scenario]) -> None:
    for scenario in scenarios:
        name = scenario.name
        for jar in (
            scenario.jar,
            scenario.jar_without_delete,
            scenario.jar_with_delete,
        ):
            deleted = session_cookie_names(name, jar)
            after = {n: v for n, v in jar.items() if n not in deleted}
            assert join_session_cookie(name, after) is None
            assert after == {
                n: v for n, v in jar.items() if not _is_session_name(name, n)
            }
            assert session_cookie_names(name, after) == []


class _CountedCookies(Mapping[str, Any]):
    """A mapping that counts how the function reads it."""

    def __init__(self, data: Dict[str, Any]) -> None:
        self._data = data
        self.reads: List[str] = []
        self.iterations = 0

    def __getitem__(self, key: str) -> Any:
        self.reads.append(key)
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        self.iterations += 1
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)


def test_p7_join_reads_only_the_cookies_that_the_marker_names() -> None:
    tag = _tag("x" * 999)

    # A marker for 999 chunks and 1 chunk cookie.
    cookies = _CountedCookies({"s": f"chunks-999-{tag}", "s_0": "x"})
    assert join_session_cookie("s", cookies) is None
    assert cookies.reads == ["s", "s_0", "s_1"]

    # 10,000 chunk cookies and no head cookie.
    cookies = _CountedCookies({f"s_{index}": "x" for index in range(10000)})
    assert join_session_cookie("s", cookies) is None
    assert cookies.reads == ["s"]

    # All 999 chunk cookies, and more cookies above them.
    cookies = _CountedCookies(
        {"s": f"chunks-999-{tag}", **{f"s_{index}": "x" for index in range(1200)}}
    )
    assert join_session_cookie("s", cookies) == "x" * 999
    assert cookies.reads == ["s"] + [f"s_{index}" for index in range(999)]
    assert cookies.iterations == 0


def test_p7_join_raises_no_error_for_hostile_cookies() -> None:
    rng = random.Random(_SEED)
    long_name = "n" * 100000
    long_value = _random_value(rng, 1_000_000)
    assert join_session_cookie(long_name, {long_name: long_value}) == long_value
    assert (
        join_session_cookie("s", {"s" * 100000: "x", "s_" + "1" * 100000: "y"}) is None
    )

    not_strings: List[Any] = [None, 7, 7.5, True, b"abc", ["abc"], {"a": "b"}, ("a",)]
    for other in not_strings:
        assert join_session_cookie("s", {"s": other}) is None
        marker = f"chunks-2-{_tag('ab')}"
        assert join_session_cookie("s", {"s": marker, "s_0": "a", "s_1": other}) is None

    values: List[Any] = not_strings + [
        "",
        "abc",
        "chunks-1",
        f"chunks-1-{_tag('abc')}",
        f"chunks-2-{_tag('abcabc')}",
        f"chunks-999-{_tag('abc')}",
        "chunks-0-0123456789abcdef",
        "\ud800",
        "\udcff\udcfe",
        "\x00",
        "caf\u00e9",
    ]
    for _ in range(3000):
        jar: Dict[Any, Any] = {}
        for key in ("s", "s_0", "s_1", "s_2", "s_01", "t"):
            if rng.random() < 0.7:
                jar[key] = rng.choice(values)
        result = join_session_cookie("s", jar)
        head = jar.get("s")
        if result is None:
            continue
        assert isinstance(head, str) and head != ""
        marker = _MARKER.fullmatch(head)
        if marker is None:
            assert result == head
        else:
            assert _tag(result) == marker.group(2)


def test_join_compares_the_tags_in_constant_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: List[Tuple[Any, Any]] = []
    compare_digest = session_cookie.hmac.compare_digest

    def spy(first: Any, second: Any) -> bool:
        calls.append((first, second))
        return compare_digest(first, second)

    monkeypatch.setattr(session_cookie.hmac, "compare_digest", spy)
    cookies = {"s": f"chunks-2-{_tag('abcdef')}", "s_0": "abc", "s_1": "def"}
    assert join_session_cookie("s", cookies) == "abcdef"
    assert calls == [(_tag("abcdef"), _tag("abcdef"))]
    cookies["s_1"] = "deF"
    assert join_session_cookie("s", cookies) is None
    assert calls[1:] == [(_tag("abcdeF"), _tag("abcdef"))]


def test_p8_chunk_cookies_with_no_head_cookie_give_none() -> None:
    rng = random.Random(_SEED)
    for _ in range(200):
        name = _random_name(rng)
        value = _random_value(rng, rng.randrange(40, 200))
        parts = _pieces(rng, value)
        chunks = {f"{name}_{index}": part for index, part in enumerate(parts)}
        marker = f"chunks-{len(parts)}-{_tag(value)}"
        assert join_session_cookie(name, {**chunks, name: marker}) == value
        # No head cookie, and a head cookie with an empty value.
        assert join_session_cookie(name, chunks) is None
        assert join_session_cookie(name, {**chunks, name: ""}) is None
        # A head cookie with a plain value, and old chunk cookies.
        plain = _random_value(rng, rng.randrange(1, 50))
        assert join_session_cookie(name, {**chunks, name: plain}) == plain


_REGEX_NAMES = ["a.b", "a*", "a+b", "^a", "a|b", ".*", "a.b*c+d^e|f", "+", "^", "|."]


@pytest.mark.parametrize("name", _REGEX_NAMES)
def test_p9_a_name_with_regex_characters_is_plain_text(name: str) -> None:
    # Cookie names that match if code uses the name as a regular expression.
    relatives = [
        "aXb",
        "aXb_0",
        "a",
        "a_0",
        "aa_0",
        "aaab_1",
        "ab_0",
        "b_0",
        "_0",
        "anything_0",
        "aXbbbcccde_0",
        "f_0",
        "._0",
    ]
    existing = [n for n in relatives if n != name and not n.startswith(name + "_")]
    existing += [name, f"{name}_0", f"{name}_1", f"{name}_7"]
    assert session_cookie_names(name, existing) == existing[-4:]

    value = "abcdefghijklmnopqrstuvwxyz" * 4
    result = split_session_cookie(name, value, existing, 1_000_000, 40 + 3 * len(name))
    written = [cookie_name for cookie_name, _ in result.cookies]
    assert written[-1] == name
    assert written[:-1] == [f"{name}_{index}" for index in range(len(written) - 1)]
    assert len(written) >= 3
    assert result.stale_names == [n for n in existing[-4:] if n not in written]

    jar = {n: "other" for n in existing}
    jar.update(result.cookies)
    assert join_session_cookie(name, jar) == value
    for relative in relatives:
        if relative != name:
            assert join_session_cookie(relative, jar) in (None, "other")


def test_p10_join_gives_only_the_value_of_the_marker(
    scenarios: List[_Scenario],
) -> None:
    rng = random.Random(_SEED)
    checked = 0
    for scenario in scenarios:
        if scenario.fits:
            continue
        checked += 1
        name, value = scenario.name, scenario.value
        cookies = dict(scenario.result.cookies)
        count = len(cookies) - 1
        assert join_session_cookie(name, cookies) == value

        # One chunk with one different character.
        index = rng.randrange(count)
        chunk = cookies[f"{name}_{index}"]
        place = rng.randrange(len(chunk))
        other = "B" if chunk[place] == "A" else "A"
        changed = chunk[:place] + other + chunk[place + 1 :]
        assert (
            join_session_cookie(name, {**cookies, f"{name}_{index}": changed}) is None
        )

        # One more character at the end of the last chunk.
        last = f"{name}_{count - 1}"
        assert join_session_cookie(name, {**cookies, last: cookies[last] + "A"}) is None

        # A correct chunk count with the tag of a different value.
        marker = f"chunks-{count}-{_tag(value + 'A')}"
        assert join_session_cookie(name, {**cookies, name: marker}) is None

        # The marker of this value and the chunks of an older value.
        older = _random_value(rng, len(value))
        older_result = split_session_cookie(
            name, older, [], 1_000_000, scenario.max_cookie_size
        )
        older_cookies = dict(older_result.cookies)
        if older != value:
            assert (
                join_session_cookie(name, {**older_cookies, name: cookies[name]})
                is None
            )
            # The chunks of two sessions.
            mixed = {**cookies, f"{name}_0": older_cookies.get(f"{name}_0", "A")}
            if mixed != cookies:
                assert join_session_cookie(name, mixed) is None

        # One chunk less, with the same tag.
        fewer = {n: v for n, v in cookies.items() if n != last}
        fewer[name] = f"chunks-{count - 1}-{_tag(value)}"
        if count > 1:
            assert join_session_cookie(name, fewer) is None

        # The same value with a different place of the cut is the value.
        if count > 1 and len(cookies[f"{name}_0"]) > 1:
            first, second = cookies[f"{name}_0"], cookies[f"{name}_1"]
            moved = {
                **cookies,
                f"{name}_0": first[:-1],
                f"{name}_1": first[-1] + second,
            }
            assert join_session_cookie(name, moved) == value
    assert checked >= 200


# ---------------------------------------------------------------------------
# Strings with no UTF-8 form
# ---------------------------------------------------------------------------

# The form in which a cookie reader with errors="surrogateescape" gives the
# bytes FF FE, which are not valid UTF-8.
_ESCAPED_BYTES = b"\xff\xfe".decode("utf-8", "surrogateescape")


def test_join_gives_a_plain_head_value_with_no_utf8_form_as_it_is() -> None:
    assert _ESCAPED_BYTES == "\udcff\udcfe"
    assert join_session_cookie("s", {"s": _ESCAPED_BYTES}) == _ESCAPED_BYTES
    assert join_session_cookie("s", {"s": "\ud800"}) == "\ud800"
    assert join_session_cookie("s", {"s": "caf\u00e9"}) == "caf\u00e9"


def _lenient_tags(text: str) -> Dict[str, str]:
    """The tags of the bytes that the lenient error handlers give for ``text``."""
    tags: Dict[str, str] = {"incorrect tag": "0" * 16}
    for errors in (
        "surrogatepass",
        "surrogateescape",
        "replace",
        "ignore",
        "backslashreplace",
        "namereplace",
        "xmlcharrefreplace",
    ):
        try:
            data = text.encode("utf-8", errors)
        except UnicodeEncodeError:
            continue
        tags[errors] = hashlib.sha256(data).hexdigest()[:16]
    tags["U+FFFD"] = _tag("\ufffd" * len(text))
    return tags


@pytest.mark.parametrize("chunk", ["\ud800", "\udfff", "a\ud800b", _ESCAPED_BYTES])
def test_join_gives_none_for_a_chunk_with_a_lone_surrogate(chunk: str) -> None:
    tags = _lenient_tags(chunk)
    assert {"surrogatepass", "replace", "ignore", "backslashreplace"} <= set(tags)
    for tag in tags.values():
        assert join_session_cookie("s", {"s": f"chunks-1-{tag}", "s_0": chunk}) is None
        cookies = {"s": f"chunks-2-{tag}", "s_0": "a", "s_1": chunk}
        assert join_session_cookie("s", cookies) is None


def test_join_gives_none_for_the_tags_of_lenient_encoders_of_a_lone_surrogate() -> None:
    tags = _lenient_tags("\ud800")
    # The 6 ASCII bytes \ud800, and the text &#55296;.
    assert tags["backslashreplace"] == tags["namereplace"] == "fb3d435851b285a9"
    assert tags["xmlcharrefreplace"] == "cc7b0ac7e02fb1f7"
    assert "surrogateescape" not in tags
    for tag in ("fb3d435851b285a9", "cc7b0ac7e02fb1f7"):
        assert (
            join_session_cookie("s", {"s": f"chunks-1-{tag}", "s_0": "\ud800"}) is None
        )
    # The same tags are correct for the text that the encoder gives.
    assert (
        join_session_cookie("s", {"s": "chunks-1-fb3d435851b285a9", "s_0": "\\ud800"})
        == "\\ud800"
    )
    assert (
        join_session_cookie("s", {"s": "chunks-1-cc7b0ac7e02fb1f7", "s_0": "&#55296;"})
        == "&#55296;"
    )


def test_join_gives_none_for_surrogates_in_two_chunks() -> None:
    # The tag of the 4 bytes F0 9F 98 80, which are the UTF-8 form of U+1F600.
    tag = hashlib.sha256(b"\xf0\x9f\x98\x80").hexdigest()[:16]
    assert tag == "f0443a342c5ef547"
    marker = f"chunks-2-{tag}"

    # A str is a sequence of code points. Two surrogate code points are not
    # one character, and they have no UTF-8 form.
    assert (
        join_session_cookie("s", {"s": marker, "s_0": "\ud83d", "s_1": "\ude00"})
        is None
    )

    # The 4 bytes as a cookie reader with errors="surrogateescape" gives them.
    first = b"\xf0\x9f".decode("utf-8", "surrogateescape")
    second = b"\x98\x80".decode("utf-8", "surrogateescape")
    assert join_session_cookie("s", {"s": marker, "s_0": first, "s_1": second}) is None

    # The character itself has a UTF-8 form, in one chunk and in two chunks.
    assert join_session_cookie("s", {"s": f"chunks-1-{tag}", "s_0": "\U0001f600"}) == (
        "\U0001f600"
    )
    text = "a\U0001f600"
    cookies = {"s": f"chunks-2-{_tag(text)}", "s_0": "a", "s_1": "\U0001f600"}
    assert join_session_cookie("s", cookies) == text


@pytest.mark.parametrize(
    "data",
    [b"\xff\xfe", b"\xed\xa0\x80", b"\xc0\x80", b"\xf4\x90\x80\x80", b"\xe2\x82"],
    ids=["ff-fe", "surrogate", "overlong", "above-10ffff", "cut-sequence"],
)
def test_join_gives_none_for_chunk_bytes_that_are_not_valid_utf8(data: bytes) -> None:
    chunk = data.decode("utf-8", "surrogateescape")
    tag = hashlib.sha256(data).hexdigest()[:16]
    assert join_session_cookie("s", {"s": f"chunks-1-{tag}", "s_0": chunk}) is None
    assert join_session_cookie("s", {"s": chunk}) == chunk


def test_join_ignores_a_cookie_name_with_no_utf8_form() -> None:
    cookies = {
        _ESCAPED_BYTES: "x",
        "s\ud800": "y",
        "s_\ud800": "z",
        "s": f"chunks-2-{_tag('abcdef')}",
        "s_0": "abc",
        "s_1": "def",
    }
    assert join_session_cookie("s", cookies) == "abcdef"
    assert join_session_cookie("s", {_ESCAPED_BYTES: "x", "s": "plain"}) == "plain"
    assert join_session_cookie("s", {_ESCAPED_BYTES: "x", "s_0": "abc"}) is None


def test_a_name_with_no_utf8_form_is_not_a_cookie_of_the_session() -> None:
    existing = [
        _ESCAPED_BYTES,
        "s",
        "s\ud800",
        "s_\ud800",
        "s_0\udcff",
        "\udcffs_0",
        "s_0",
        "s_3",
    ]
    assert session_cookie_names("s", existing) == ["s", "s_0", "s_3"]
    result = split_session_cookie("s", "abc", existing, 1_000_000)
    assert result.cookies == [("s", "abc")]
    assert result.stale_names == ["s_0", "s_3"]


def test_a_name_argument_with_no_utf8_form_raises_value_error() -> None:
    for name in ("\ud800", "s\udcff", _ESCAPED_BYTES):
        with pytest.raises(ValueError):
            join_session_cookie(name, {})
        with pytest.raises(ValueError):
            session_cookie_names(name, [])
        with pytest.raises(ValueError):
            split_session_cookie(name, "abc", [], 1_000_000)
    with pytest.raises(ValueError):
        split_session_cookie("s", "abc\ud800", [], 1_000_000)


# ---------------------------------------------------------------------------
# Containers and types
# ---------------------------------------------------------------------------

_MARKER_ABC = "chunks-1-ba7816bf8f01cfea"


def test_none_as_a_container_raises_type_error() -> None:
    nothing: Any = None
    with pytest.raises(TypeError):
        session_cookie_names("s", nothing)
    with pytest.raises(TypeError):
        split_session_cookie("s", "abc", nothing, 1_000_000)
    with pytest.raises(TypeError):
        join_session_cookie("s", nothing)


def test_a_none_element_and_a_none_value_are_ignored() -> None:
    names: Any = ["s", None, "s_0", None, "t"]
    assert session_cookie_names("s", names) == ["s", "s_0"]
    assert split_session_cookie("s", "abc", names, 1_000_000).stale_names == ["s_0"]
    cookies: Any = {"s": None, "s_0": "abc"}
    assert join_session_cookie("s", cookies) is None
    cookies = {"s": _MARKER_ABC, "s_0": None}
    assert join_session_cookie("s", cookies) is None
    cookies = {"s": _MARKER_ABC, "s_0": "abc", "s_1": None, "t": None}
    assert join_session_cookie("s", cookies) == "abc"


def test_a_tuple_element_raises_type_error() -> None:
    cookies = {"s": _MARKER_ABC, "s_0": "abc", "theme": "x"}
    items: Any = cookies.items()
    with pytest.raises(TypeError):
        session_cookie_names("s", items)
    with pytest.raises(TypeError):
        split_session_cookie("s", "abc", items, 1_000_000)
    for names in (["s", ("s_0", "abc")], [("s",)], ["t", "u", ()], iter([("s", "x")])):
        elements: Any = names
        with pytest.raises(TypeError):
            session_cookie_names("s", elements)
    # The names and the mapping itself are correct arguments.
    assert session_cookie_names("s", cookies.keys()) == ["s", "s_0"]
    assert session_cookie_names("s", cookies) == ["s", "s_0"]
    assert split_session_cookie("s", "abc", cookies, 1_000_000).stale_names == ["s_0"]


def test_an_element_that_is_not_a_str_is_ignored() -> None:
    names: Any = [
        b"s",
        "s_0",
        b"s_0",
        7,
        7.5,
        True,
        ["s"],
        {"s": 1},
        bytearray(b"s"),
        "s",
    ]
    assert session_cookie_names("s", names) == ["s_0", "s"]
    result = split_session_cookie("s", "abc", names, 1_000_000)
    assert result.stale_names == ["s_0"]


@pytest.mark.parametrize(
    "existing_names",
    [
        "s",
        "s_0",
        "",
        b"s",
        b"",
        bytearray(b"s"),
        memoryview(b"s"),
        7,
        7.5,
        True,
        object(),
    ],
    ids=lambda existing_names: type(existing_names).__name__,
)
def test_a_wrong_kind_of_existing_names_raises_type_error(existing_names: Any) -> None:
    with pytest.raises(TypeError):
        session_cookie_names("s", existing_names)
    with pytest.raises(TypeError):
        split_session_cookie("s", "abc", existing_names, 1_000_000)


class _ReadOnlyCookies(Mapping[str, str]):
    """A mapping that is not a dict, as some frameworks give for the cookies."""

    def __init__(self, data: Dict[str, str]) -> None:
        self._data = dict(data)

    def __getitem__(self, key: str) -> str:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)


def _one_time(names: List[str]) -> Iterator[str]:
    yield from names


def test_each_usual_container_of_names_gives_the_same_names() -> None:
    cookies = {"theme": "x", "s": _MARKER_ABC, "s_0": "abc", "s_4": "old"}
    names = list(cookies)
    simple_cookie = _simple_cookie(cookies)
    containers: List[Any] = [
        names,
        tuple(names),
        cookies,
        cookies.keys(),
        OrderedDict(cookies),
        MappingProxyType(cookies),
        _ReadOnlyCookies(cookies),
        simple_cookie,
        iter(names),
        _one_time(names),
        (cookie_name for cookie_name in names),
    ]
    for container in containers:
        assert session_cookie_names("s", container) == ["s", "s_0", "s_4"]
    for container in (set(names), frozenset(names)):
        assert sorted(session_cookie_names("s", container)) == ["s", "s_0", "s_4"]
    containers = [
        names,
        cookies,
        cookies.keys(),
        _ReadOnlyCookies(cookies),
        iter(names),
    ]
    for container in containers:
        result = split_session_cookie("s", "abc", container, 1_000_000)
        assert result == SplitSessionCookieResult([("s", "abc")], ["s_0", "s_4"])


def test_each_usual_mapping_of_cookies_gives_the_same_session() -> None:
    cookies = {"theme": "x", "s": _MARKER_ABC, "s_0": "abc", "s_4": "old"}
    mappings: List[Any] = [
        cookies,
        OrderedDict(cookies),
        MappingProxyType(cookies),
        _ReadOnlyCookies(cookies),
        defaultdict(str, cookies),
    ]
    for mapping in mappings:
        assert join_session_cookie("s", mapping) == "abc"


def test_join_does_not_change_a_defaultdict() -> None:
    cookies = defaultdict(str, {"s": f"chunks-3-{_tag('abc')}", "s_0": "a"})
    assert join_session_cookie("s", cookies) is None
    assert join_session_cookie("t", cookies) is None
    assert dict(cookies) == {"s": f"chunks-3-{_tag('abc')}", "s_0": "a"}


@pytest.mark.parametrize(
    "cookies",
    [
        [("s", "abc")],
        (("s", "abc"),),
        {"s"},
        "s=abc",
        b"s=abc",
        7,
        True,
        _IndexOnly({"s": "abc"}),
        _NotAMapping({"s": "abc"}),
        _simple_cookie({"s": "abc"}),
        SimpleCookie(),
    ],
    ids=lambda cookies: type(cookies).__name__,
)
def test_a_wrong_kind_of_cookies_raises_type_error(cookies: Any) -> None:
    with pytest.raises(TypeError):
        join_session_cookie("s", cookies)


def test_a_bytes_cookie_value_is_an_absent_cookie() -> None:
    cookies: Any = {"s": b"abc"}
    assert join_session_cookie("s", cookies) is None
    cookies = {"s": _MARKER_ABC, "s_0": b"abc"}
    assert join_session_cookie("s", cookies) is None


class _Text(str):
    """A subclass of str, as some frameworks give for a cookie value."""


def test_a_subclass_of_str_is_a_str() -> None:
    name = _Text("s")
    names = [_Text("s"), _Text("s_0"), _Text("t")]
    assert session_cookie_names(name, names) == ["s", "s_0"]
    cookies: Dict[str, str] = {
        _Text("s"): _Text(_MARKER_ABC),
        _Text("s_0"): _Text("abc"),
    }
    assert join_session_cookie(name, cookies) == "abc"
    result = split_session_cookie(name, _Text("abc"), names, 1_000_000)
    assert result.cookies == [("s", "abc")]


@pytest.mark.parametrize(
    "size", [4.0, 27.5, 1e6, True, False, None, "27", b"27", [27], (27,), {27}, 27 + 0j]
)
def test_a_size_that_is_not_an_int_raises_type_error(size: Any) -> None:
    with pytest.raises(TypeError):
        split_session_cookie("s", "abc", [], 1_000_000, size)
    with pytest.raises(TypeError):
        split_session_cookie("s", "abc", [], size)
    with pytest.raises(TypeError):
        split_session_cookie("s", "abc", [], max_total_size=size)
    with pytest.raises(TypeError):
        split_session_cookie("s", "abc", [], 1_000_000, max_cookie_size=size)


def test_a_size_above_the_32_bit_range_is_an_int() -> None:
    expected = split_session_cookie("s", "abc", ["s_0"], 1_000_000, 27)
    assert expected == SplitSessionCookieResult([("s", "abc")], ["s_0"])
    assert split_session_cookie("s", "abc", ["s_0"], 1_000_000_000_000, 27) == expected
    assert split_session_cookie("s", "abc", ["s_0"], 10**30, 10**30) == expected
    value = "abcdefghijklmnopqrstuvwxyz"
    chunks = split_session_cookie("s", value, [], 1_000_000, 27)
    assert split_session_cookie("s", value, [], 1_000_000_000_000, 27) == chunks
    assert split_session_cookie("s", value, [], 2**63 - 1, 27) == chunks
    assert len(chunks.cookies) == 3


def test_a_name_and_an_element_above_255_bytes_are_permitted() -> None:
    name = "n" * 300
    assert len(name.encode("utf-8")) > 255
    long_element = f"{name}_{'7' * 400}"
    existing = [name, f"{name}_0", long_element, f"{name}x"]
    assert session_cookie_names(name, existing) == [name, f"{name}_0", long_element]
    assert join_session_cookie(name, {name: "abc"}) == "abc"
    result = split_session_cookie(name, "abc" * 2000, existing, 1_000_000)
    written = [cookie_name for cookie_name, _ in result.cookies]
    assert written == [f"{name}_0", f"{name}_1", name]
    assert result.stale_names == [long_element]
    assert join_session_cookie(name, dict(result.cookies)) == "abc" * 2000


@pytest.mark.parametrize("name", [None, 7, 7.5, True, b"s", ["s"], ("s",), {"s": 1}])
def test_a_name_that_is_not_a_str_raises_type_error(name: Any) -> None:
    with pytest.raises(TypeError):
        join_session_cookie(name, {})
    with pytest.raises(TypeError):
        session_cookie_names(name, [])
    with pytest.raises(TypeError):
        split_session_cookie(name, "abc", [], 1_000_000)


@pytest.mark.parametrize("value", [None, 7, 7.5, True, b"abc", ["abc"], ("abc",)])
def test_a_value_that_is_not_a_str_raises_type_error(value: Any) -> None:
    with pytest.raises(TypeError):
        split_session_cookie("s", value, [], 1_000_000)


def test_split_raises_only_value_error_and_type_error() -> None:
    # UnicodeError is a subclass of ValueError. The error must be ValueError itself.
    for name, value in (("s\u00e9", "abc"), ("s", "abc\u00e9"), ("s", "\ud800")):
        with pytest.raises(ValueError) as caught:
            split_session_cookie(name, value, [], 1_000_000)
        assert type(caught.value) is ValueError


# ---------------------------------------------------------------------------
# The public names
# ---------------------------------------------------------------------------


def test_the_public_names() -> None:
    assert sorted(session_cookie.__all__) == [
        "DEFAULT_MAX_COOKIE_SIZE",
        "SplitSessionCookieResult",
        "join_session_cookie",
        "session_cookie_names",
        "split_session_cookie",
    ]
    assert DEFAULT_MAX_COOKIE_SIZE == 3936 == 4096 - 160


def test_the_signatures() -> None:
    empty = inspect.Parameter.empty
    split = inspect.signature(split_session_cookie).parameters
    assert list(split) == [
        "name",
        "value",
        "existing_names",
        "max_total_size",
        "max_cookie_size",
    ]
    # existing_names and max_total_size have no default.
    for parameter in ("name", "value", "existing_names", "max_total_size"):
        assert split[parameter].default is empty
    assert split["max_cookie_size"].default == DEFAULT_MAX_COOKIE_SIZE
    assert list(inspect.signature(join_session_cookie).parameters) == [
        "name",
        "cookies",
    ]
    names = inspect.signature(session_cookie_names).parameters
    assert list(names) == ["name", "existing_names"]
    assert names["existing_names"].default is empty

    required: Any = split_session_cookie
    with pytest.raises(TypeError):
        required("s", "abc")
    with pytest.raises(TypeError):
        required("s", "abc", [])
    with pytest.raises(TypeError):
        required("s", "abc", max_total_size=1_000_000)


def test_the_arguments_have_names() -> None:
    result = split_session_cookie(
        name="s",
        value="abcdefghijklmnopqrstuvwxyz",
        existing_names=["s_2", "s_1"],
        max_total_size=1_000_000,
        max_cookie_size=27,
    )
    assert isinstance(result, SplitSessionCookieResult)
    assert result.cookies == [
        ("s_0", "abcdefghijklmnopqrstuvw"),
        ("s_1", "xyz"),
        ("s", "chunks-2-71c480df93d6ae2f"),
    ]
    assert result.stale_names == ["s_2"]
    assert join_session_cookie(name="s", cookies=dict(result.cookies)) == (
        "abcdefghijklmnopqrstuvwxyz"
    )
    assert session_cookie_names(name="s", existing_names=["s_2", "t"]) == ["s_2"]


def test_the_default_of_max_cookie_size() -> None:
    value = "a" * 3924 + "b" * 100
    by_default = split_session_cookie("wos_session", value, [], 1_000_000)
    explicit = split_session_cookie("wos_session", value, [], 1_000_000, 3936)
    assert by_default == explicit
    assert by_default.cookies[0] == ("wos_session_0", "a" * 3922)
    # The name of 11 bytes, one byte for = and a value of 3924 bytes are 3936 bytes.
    fits = split_session_cookie("wos_session", "a" * 3924, [], 1_000_000)
    assert fits.cookies == [("wos_session", "a" * 3924)]
    assert (
        len(split_session_cookie("wos_session", "a" * 3925, [], 1_000_000).cookies) == 3
    )


# ---------------------------------------------------------------------------
# With the seal functions of the SDK
# ---------------------------------------------------------------------------

_COOKIE_PASSWORD = Fernet.generate_key().decode("utf-8")
_COOKIE_NAME = "wos_session"


def _sealed_session(token_length: int) -> Tuple[str, Dict[str, Any]]:
    rng = random.Random(token_length)
    data = {
        "access_token": "".join(
            rng.choice(_LIGHT_ALPHABET) for _ in range(token_length)
        ),
        "refresh_token": "refresh_token_of_a_test",
        "user": {"id": "user_01", "email": "user@example.com"},
    }
    sealed = seal_session_from_auth_response(
        access_token=data["access_token"],
        refresh_token=data["refresh_token"],
        user=data["user"],
        cookie_password=_COOKIE_PASSWORD,
    )
    return sealed, data


@pytest.mark.parametrize("token_length", [1, 2, 3, 100, 2000, 6000, 20000])
def test_a_sealed_session_is_a_valid_value(token_length: int) -> None:
    sealed, data = _sealed_session(token_length)
    assert set(sealed) <= set(string.ascii_letters + string.digits + "-_=")
    result = split_session_cookie(_COOKIE_NAME, sealed, [], 1_000_000)
    for cookie_name, cookie_value in result.cookies:
        assert _cookie_size(cookie_name, cookie_value) <= DEFAULT_MAX_COOKIE_SIZE
    joined = join_session_cookie(_COOKIE_NAME, dict(result.cookies))
    assert joined is not None and joined == sealed
    assert unseal_data(joined, _COOKIE_PASSWORD) == data


def test_a_small_sealed_session_stays_in_one_cookie() -> None:
    sealed, _ = _sealed_session(2000)
    assert len(_COOKIE_NAME) + 1 + len(sealed) < 4096
    result = split_session_cookie(_COOKIE_NAME, sealed, [_COOKIE_NAME], 6000)
    assert result == SplitSessionCookieResult([(_COOKIE_NAME, sealed)], [])
    # A cookie that an application wrote with no helper.
    assert join_session_cookie(_COOKIE_NAME, {_COOKIE_NAME: sealed}) == sealed


def test_a_large_sealed_session_goes_into_chunk_cookies() -> None:
    sealed, data = _sealed_session(4000)
    assert len(_COOKIE_NAME) + 1 + len(sealed) > 4096
    earlier = [
        _COOKIE_NAME,
        f"{_COOKIE_NAME}_0",
        f"{_COOKIE_NAME}_1",
        f"{_COOKIE_NAME}_2",
    ]
    result = split_session_cookie(_COOKIE_NAME, sealed, earlier, 8000)
    assert [cookie_name for cookie_name, _ in result.cookies] == [
        f"{_COOKIE_NAME}_0",
        f"{_COOKIE_NAME}_1",
        _COOKIE_NAME,
    ]
    assert result.cookies[-1][1] == f"chunks-2-{_tag(sealed)}"
    assert result.stale_names == [f"{_COOKIE_NAME}_2"]
    assert _total_size(result.cookies) <= 8000
    joined = join_session_cookie(_COOKIE_NAME, dict(result.cookies))
    assert joined is not None and joined == sealed
    assert unseal_data(joined, _COOKIE_PASSWORD) == data


def test_split_refuses_a_sealed_session_above_max_total_size() -> None:
    sealed, _ = _sealed_session(6000)
    assert len(sealed) > 6688
    with pytest.raises(ValueError) as caught:
        split_session_cookie(_COOKIE_NAME, sealed, [_COOKIE_NAME], 6688)
    assert type(caught.value) is ValueError
    # The same session is correct for a larger limit.
    assert len(split_session_cookie(_COOKIE_NAME, sealed, [], 20000).cookies) == 4


def test_the_unseal_function_refuses_a_marker() -> None:
    # A reader that does not use join_session_cookie gets the marker.
    sealed, _ = _sealed_session(4000)
    result = split_session_cookie(_COOKIE_NAME, sealed, [], 8000)
    marker = dict(result.cookies)[_COOKIE_NAME]
    assert marker.startswith("chunks-2-")
    with pytest.raises(InvalidToken):
        unseal_data(marker, _COOKIE_PASSWORD)


def test_a_sealed_session_is_not_a_marker() -> None:
    with pytest.raises(ValueError):
        split_session_cookie("s", _MARKER_ABC, [], 1_000_000)
    for token_length in (1, 4000):
        sealed, _ = _sealed_session(token_length)
        assert _MARKER.fullmatch(sealed) is None
    assert _MARKER.fullmatch(seal_data({}, _COOKIE_PASSWORD)) is None


# ---------------------------------------------------------------------------
# The text of an error
# ---------------------------------------------------------------------------


def _error_text(error: BaseException) -> str:
    """The message, the text form and the traceback text of an error.

    The result also has the message and the text form of each earlier error.
    An earlier error is the cause of an error. If the error has no cause, it
    is the context of the error.
    """
    chain: List[BaseException] = []
    link: Optional[BaseException] = error
    while link is not None and link not in chain:
        chain.append(link)
        link = link.__cause__ or link.__context__
    texts = [text for item in chain for text in (str(item), repr(item))]
    texts += traceback.format_exception(type(error), error, error.__traceback__)
    return "\n".join(texts)


def _parts(text: str) -> Set[str]:
    """Each part of ``text`` that has 8 characters."""
    return {text[start : start + 8] for start in range(len(text) - 7)}


class _Opaque:
    """An object that is not a str and not a container. ``repr`` gives ``text``."""

    def __init__(self, text: str) -> None:
        self._text = text

    def __repr__(self) -> str:
        return self._text


def test_an_error_text_has_no_part_of_a_sealed_session() -> None:
    sealed, _ = _sealed_session(2000)
    # A sealed session with = at its end is not a valid cookie name.
    assert sealed.endswith("=") and len(sealed) > 2500
    # The same text with no = at its end is a valid cookie name.
    as_name = sealed.rstrip("=")
    assert session_cookie_names(as_name, [as_name]) == [as_name]
    as_bytes: Any = sealed.encode("ascii")
    as_pairs: Any = [(sealed, sealed)]
    as_header: Any = f"{_COOKIE_NAME}={sealed}"
    base_cookie: Any = _simple_cookie({_COOKIE_NAME: sealed})
    opaque: Any = _Opaque(sealed)
    nothing: Any = None
    split: Any = split_session_cookie
    join: Any = join_session_cookie
    names: Any = session_cookie_names
    large = 1_000_000
    short = sealed[:100]
    # This size is sufficient for a chunk cookie, but not for the head cookie.
    limit = len(as_name) + 7
    calls: Dict[str, Callable[[], Any]] = {
        # The name and the value in the incorrect sequence.
        "split, sequence": lambda: split(sealed, _COOKIE_NAME, [], large),
        "split, sequence, chunks": lambda: split(sealed, sealed, [], large),
        # A sealed session as the name.
        "join, name": lambda: join(sealed, {sealed: sealed}),
        "names, name": lambda: names(sealed, [sealed]),
        "split, name type": lambda: split(as_bytes, sealed, [], large),
        "split, name object": lambda: split(opaque, sealed, [], large),
        "join, name type": lambda: join(as_bytes, {}),
        "join, name object": lambda: join(opaque, {}),
        "names, name type": lambda: names(as_bytes, []),
        "names, name object": lambda: names(opaque, []),
        "split, empty name": lambda: split("", sealed, [sealed], large),
        # The other arguments.
        "split, value": lambda: split(_COOKIE_NAME, sealed + ";", [], large),
        "split, value type": lambda: split(_COOKIE_NAME, as_bytes, [], large),
        "split, value object": lambda: split(_COOKIE_NAME, opaque, [], large),
        "split, empty value": lambda: split(as_name, "", [as_name], large),
        "split, marker": lambda: split(as_name, _MARKER_ABC, [], large),
        "split, total size type": lambda: split(as_name, sealed, [], as_name),
        "split, total size object": lambda: split(as_name, sealed, [], opaque),
        "split, size type": lambda: split(as_name, sealed, [], large, as_name),
        "split, size object": lambda: split(as_name, sealed, [], large, opaque),
        "split, total size": lambda: split(as_name, sealed, [as_name], 100),
        "split, chunk size": lambda: split(as_name, sealed, [], large, 5),
        "split, head size": lambda: split(as_name, short, [], large, limit),
        "split, chunk count": lambda: split("s", sealed, [], large, 8),
        "split, names type": lambda: split(as_name, sealed, sealed, large),
        "split, names object": lambda: split(as_name, sealed, opaque, large),
        "split, pairs": lambda: split(as_name, sealed, as_pairs, large),
        "split, arguments": lambda: split(sealed, sealed),
        "names, names type": lambda: names(as_name, sealed),
        "names, bytes": lambda: names(as_name, as_bytes),
        "names, object": lambda: names(as_name, opaque),
        "names, pairs": lambda: names(as_name, as_pairs),
        "join, text": lambda: join(as_name, as_header),
        "join, pairs": lambda: join(as_name, as_pairs),
        "join, object": lambda: join(as_name, opaque),
        "join, none": lambda: join(as_name, nothing),
        "join, base cookie": lambda: join(as_name, base_cookie),
    }
    secret = _parts(sealed) | _parts(_MARKER_ABC)
    for label, call in calls.items():
        with pytest.raises((TypeError, ValueError)) as caught:
            call()
        # The text has no part of the sealed session and no part of the marker.
        assert not secret & _parts(_error_text(caught.value)), label
