"""Versions and ranges (spec §3): pure helpers, no state."""
from __future__ import annotations

import re

_VERSION = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")
PACKAGE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def parse_version(text) -> tuple[int, int, int] | None:
    """`MAJOR.MINOR.PATCH` as a comparable tuple, or None when `text` is not a version."""
    if not isinstance(text, str):
        return None
    found = _VERSION.fullmatch(text)
    if not found:
        return None
    return (int(found.group(1)), int(found.group(2)), int(found.group(3)))


def is_package_name(text) -> bool:
    return isinstance(text, str) and PACKAGE_NAME.fullmatch(text) is not None


def is_id(text) -> bool:
    return isinstance(text, str) and ID.fullmatch(text) is not None


def range_ok(rng: dict) -> bool:
    """A range whose bounds are versions or null, and `introduced` older than `fixed`."""
    lo, hi = rng.get("introduced"), rng.get("fixed")
    lo_v = None if lo is None else parse_version(lo)
    hi_v = None if hi is None else parse_version(hi)
    if (lo is not None and lo_v is None) or (hi is not None and hi_v is None):
        return False
    return lo_v is None or hi_v is None or lo_v < hi_v


def compile_ranges(ranges: list[dict]) -> list[tuple]:
    """Ranges as (introduced tuple or None, fixed tuple or None)."""
    return [(None if r["introduced"] is None else parse_version(r["introduced"]),
             None if r["fixed"] is None else parse_version(r["fixed"])) for r in ranges]


def inside(v: tuple, compiled: list[tuple]) -> bool:
    """Whether version tuple `v` lies inside any compiled range."""
    for lo, hi in compiled:
        if (lo is None or v >= lo) and (hi is None or v < hi):
            return True
    return False
