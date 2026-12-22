"""Versions, ranges and names (stage-1 §3, stage-2 "Versions"): pure helpers, no state.

`version_key(ecosystem, text)` turns a version into a tuple that sorts in its ecosystem's
order; two texts are the same version exactly when their keys are equal.
"""
from __future__ import annotations

import functools
import re

ECOSYSTEMS = ("plain", "wren", "heron", "crane")
LONGEST = 64
_N = r"(?:0|[1-9][0-9]{0,8})"
_PLAIN = re.compile(rf"({_N})\.({_N})\.({_N})")
_IDENT = r"[0-9A-Za-z-]+"
_WREN = re.compile(rf"({_N})\.({_N})\.({_N})(?:-({_IDENT}(?:\.{_IDENT})*))?"
                   rf"(?:\+{_IDENT}(?:\.{_IDENT})*)?")
_HERON = re.compile(rf"(?:({_N})!)?({_N}(?:\.{_N}){{0,4}})(?:(a|b|rc)({_N})|\.(post|dev)({_N}))?")
_CRANE = re.compile(rf"(?:({_N}):)?([0-9][0-9A-Za-z.+~]*)(?:-([0-9A-Za-z.+~]+))?")
_NUMBER = re.compile(_N)
_HERON_RANK = {"dev": 0, "a": 1, "b": 2, "rc": 3, None: 4, "post": 5}
PACKAGE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def _plain(text: str):
    found = _PLAIN.fullmatch(text)
    return None if not found else tuple(int(n) for n in found.groups())


def _wren(text: str):
    found = _WREN.fullmatch(text)
    if not found:
        return None
    core = tuple(int(n) for n in found.groups()[:3])
    if found[4] is None:
        return (core, 1, ())                   # no pre-release: newer than any pre-release
    ids = []
    for identifier in found[4].split("."):
        if identifier.isdigit():
            if not _NUMBER.fullmatch(identifier):
                return None
            ids.append((1, int(identifier), ""))   # numeric: newer than alphanumeric
        else:
            ids.append((0, 0, identifier))
    return (core, 0, tuple(ids))               # a shorter equal prefix sorts first


def _heron(text: str):
    found = _HERON.fullmatch(text)
    if not found:
        return None
    epoch, release, pre, pre_n, other, other_n = found.groups()
    numbers = [int(n) for n in release.split(".")]
    while numbers and numbers[-1] == 0:        # the shorter release is followed by zeros
        numbers.pop()
    kind, n = (pre, pre_n) if pre else (other, other_n)
    return (int(epoch or 0), tuple(numbers), _HERON_RANK[kind], int(n or 0))


def _crane_char(char: str) -> int:
    """`~` < end of a run < letters < `.` < `+`."""
    if char == "~":
        return -1
    if char == ".":
        return 300
    if char == "+":
        return 301
    return ord(char)


_RUNS = re.compile(r"([^0-9]*)([0-9]*)")
_END_PAIR = ((0,), 0)                          # an empty non-digit run, then an empty digit run


def _crane_part(text: str) -> tuple:
    pairs = [((*map(_crane_char, letters), 0), int(digits or 0))
             for letters, digits in _RUNS.findall(text) if letters or digits]
    # The closing END pair stands for the empty runs after the last one, so a part that
    # stops where another goes on compares as the spec says (e.g. "0" is newer than "0~1").
    return (*pairs, _END_PAIR)


def _crane(text: str):
    found = _CRANE.fullmatch(text)
    if not found or re.search(r"[0-9]{10}", text):
        return None
    epoch, upstream, revision = found.groups()
    return (int(epoch or 0), _crane_part(upstream), _crane_part(revision or "0"))


_ORDERS = {"plain": _plain, "wren": _wren, "heron": _heron, "crane": _crane}


@functools.lru_cache(maxsize=65536)
def version_key(ecosystem: str, text) -> tuple | None:
    """What a version of `ecosystem` sorts by, or None when `text` is not one of its
    versions (or longer than 64 characters)."""
    order = _ORDERS.get(ecosystem)
    if order is None or not isinstance(text, str) or len(text) > LONGEST \
            or not text.isascii():
        return None
    return order(text)


def parse_version(text) -> tuple | None:
    """A `plain` version's key (stage 1)."""
    return version_key("plain", text)


def is_package_name(text) -> bool:
    return isinstance(text, str) and PACKAGE_NAME.fullmatch(text) is not None


def is_id(text) -> bool:
    return isinstance(text, str) and ID.fullmatch(text) is not None


def range_ok(rng: dict, ecosystem: str = "plain") -> bool:
    """A range whose bounds are versions of `ecosystem` or null, introduced older than fixed."""
    lo, hi = rng.get("introduced"), rng.get("fixed")
    lo_v = None if lo is None else version_key(ecosystem, lo)
    hi_v = None if hi is None else version_key(ecosystem, hi)
    if (lo is not None and lo_v is None) or (hi is not None and hi_v is None):
        return False
    return lo_v is None or hi_v is None or lo_v < hi_v


def compile_ranges(ranges: list[dict], ecosystem: str = "plain") -> list[tuple]:
    """Ranges as (introduced key or None, fixed key or None)."""
    return [(None if r["introduced"] is None else version_key(ecosystem, r["introduced"]),
             None if r["fixed"] is None else version_key(ecosystem, r["fixed"]))
            for r in ranges]


def inside(v: tuple, compiled: list[tuple]) -> bool:
    """Whether version key `v` lies inside any compiled range."""
    for lo, hi in compiled:
        if (lo is None or v >= lo) and (hi is None or v < hi):
            return True
    return False
