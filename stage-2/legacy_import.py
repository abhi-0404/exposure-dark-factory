"""Takes over the state of a stage-1 service: converts its export into stage-2 journal entries.

A stage-1 export is {"format": "exposure-journal/1", "entries": [...]}: a reset entry followed by
the requests answered since, each with the caller, Idempotency-Key, request fingerprint, status
and response it was given. Every package in it is in `plain`, which is also what a request
without an "ecosystem" means, so the entries replay unchanged through the stage-2 engine and the
stored responses are repeated exactly as stage 1 gave them.
"""
from __future__ import annotations

LEGACY_FORMAT = "exposure-journal/1"
COMMANDS = {"token", "release", "advisory", "exploited", "scan", "change", "plan"}
ENTRY_FIELDS = {"t", "caller", "key", "fp", "status", "resp", "cmd"}
CMD_FIELDS = {"name", "id", "body"}


def convert(document: dict) -> list[dict]:
    """The stage-2 entries for a stage-1 export. Raises ValueError for anything else."""
    if not isinstance(document, dict) or document.get("format") != LEGACY_FORMAT:
        raise ValueError("not a stage-1 export")
    entries = document.get("entries")
    if not isinstance(entries, list) or set(document) != {"format", "entries"}:
        raise ValueError("a stage-1 export holds a list of entries")
    for position, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError("entry is not an object")
        if position == 0 and entry.get("t") != "reset":
            raise ValueError("the first entry must be a reset")
        if entry.get("t") == "reset":
            if position != 0 or set(entry) != {"t", "body"} or not isinstance(entry["body"], dict):
                raise ValueError("bad reset entry")
        else:
            _check_request(entry)
    return entries


def _check_request(entry: dict) -> None:
    if entry.get("t") != "req" or set(entry) != ENTRY_FIELDS:
        raise ValueError("unknown entry")
    if not (isinstance(entry["caller"], str) and isinstance(entry["key"], str)
            and isinstance(entry["fp"], str) and isinstance(entry["resp"], dict)
            and isinstance(entry["status"], int) and not isinstance(entry["status"], bool)):
        raise ValueError("bad request entry")
    command = entry["cmd"]
    if command is None:
        return
    if (not isinstance(command, dict) or set(command) != CMD_FIELDS
            or command["name"] not in COMMANDS or not isinstance(command["body"], dict)
            or not (command["id"] is None or isinstance(command["id"], str))):
        raise ValueError("bad command")
    if _names_ecosystem(command["body"]):
        raise ValueError("a stage-1 request has no ecosystem")


def _names_ecosystem(value) -> bool:
    if isinstance(value, dict):
        return "ecosystem" in value or any(_names_ecosystem(v) for v in value.values())
    if isinstance(value, list):
        return any(_names_ecosystem(v) for v in value)
    return False
