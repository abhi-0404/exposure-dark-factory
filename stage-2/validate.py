"""Request validation: pure functions from decoded JSON to checked values (spec §3, §4).

Every check raises `Invalid`, which the api layer turns into `422 validation_failed`.
Nothing here knows about state, callers or HTTP.
"""
import json
import re

try:
    from engine.versions import version_key as _ecosystem_key
except ImportError:      # the engine has not got ecosystems yet: plain only
    _ecosystem_key = None

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
VERSION = re.compile(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")
MAX_KEY = 200
MAX_VERSION = 64
ECOSYSTEMS = ("plain", "wren", "heron", "crane")


class Invalid(Exception):
    """A request the spec calls `422 validation_failed`."""


def _reject_constant(text):
    raise Invalid(f"{text} is not valid JSON")


def decode(raw):
    """The JSON object of a request body."""
    try:
        value = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except Invalid:
        raise
    except (ValueError, RecursionError):
        raise Invalid("the body is not valid JSON") from None
    if not isinstance(value, dict):
        raise Invalid("the body must be a JSON object")
    return value


# --- scalars ----------------------------------------------------------------------------

def is_int(value):
    """An integer, and not a boolean."""
    return type(value) is int  # pylint: disable=unidiomatic-typecheck


def integer(value, name, low=None, high=None):
    """An integer within [low, high]."""
    if not is_int(value):
        raise Invalid(f"{name} must be an integer")
    if (low is not None and value < low) or (high is not None and value > high):
        raise Invalid(f"{name} is out of range")
    return value


def day(value, name="day"):
    """A day: an integer, 0 or more."""
    return integer(value, name, low=0)


def _text(value, pattern, name):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Invalid(f"{name} is not valid")
    return value


def ident(value, name="id"):
    """A team, deployment or advisory id."""
    return _text(value, ID, name)


def package(value, name="package"):
    """A package name."""
    return _text(value, NAME, name)


def ecosystem(value="plain", name="ecosystem"):
    """An ecosystem name; absent means plain."""
    if not isinstance(value, str) or value not in ECOSYSTEMS:
        raise Invalid(f"{name} must be one of {', '.join(ECOSYSTEMS)}")
    return value


def version_key(eco, text):
    """A version of ecosystem `eco` as a comparable key; equal keys are the same version.
    Raises ValueError when `text` is not a version of that ecosystem."""
    if eco == "plain" or _ecosystem_key is None:
        found = VERSION.fullmatch(text)
        if not found:
            raise ValueError(text)
        return tuple(int(part) for part in found.groups())
    key = _ecosystem_key(eco, text)
    if key is None:
        raise ValueError(text)
    return key


def version(value, eco="plain", name="version"):
    """A version of ecosystem `eco`, at most 64 characters, as written."""
    if not isinstance(value, str) or len(value) > MAX_VERSION:
        raise Invalid(f"{name} is not valid")
    try:
        version_key(eco, value)
    except (ValueError, TypeError):
        raise Invalid(f"{name} is not a {eco} version") from None
    return value


def token(value, name="token"):
    """A token: a non-empty string."""
    if not isinstance(value, str) or not value:
        raise Invalid(f"{name} must be a non-empty string")
    return value


# --- objects ----------------------------------------------------------------------------

def fields(value, name, required=(), optional=()):
    """`value` must be an object with every `required` field and no field beyond `optional`."""
    if not isinstance(value, dict):
        raise Invalid(f"{name} must be an object")
    for field in required:
        if field not in value:
            raise Invalid(f"{name}.{field} is missing")
    for field in value:
        if field not in required and field not in optional:
            raise Invalid(f"{name}.{field} is not a field of {name}")
    return value


def items(value, name, low=0, high=None):
    """`value` must be a list of `low` to `high` entries."""
    if not isinstance(value, list):
        raise Invalid(f"{name} must be a list")
    if len(value) < low or (high is not None and len(value) > high):
        raise Invalid(f"{name} has too many or too few entries")
    return value


def windows(value, name="windows"):
    """A non-empty list of distinct integers from 0 to 6."""
    items(value, name, low=1, high=7)
    for one in value:
        integer(one, name, 0, 6)
    if len(set(value)) != len(value):
        raise Invalid(f"{name} must be distinct")
    return list(value)


def criticality(value):
    """A criticality: 1 to 5."""
    return integer(value, "criticality", 1, 5)


def running(value, name="packages"):
    """The list of `{ecosystem, package, version}` a scan reports."""
    seen = set()
    out = []
    for one in items(value, name):
        fields(one, name, required=("package", "version"), optional=("ecosystem",))
        eco = ecosystem(one.get("ecosystem", "plain"))
        entry = {"ecosystem": eco, "package": package(one["package"]),
                 "version": version(one["version"], eco)}
        if (eco, entry["package"]) in seen:
            raise Invalid(f"{name} lists {eco} {entry['package']} twice")
        seen.add((eco, entry["package"]))
        out.append(entry)
    return out


def ranges(value, eco="plain"):
    """1 to 10 ranges, each `{introduced, fixed}` with introduced older than fixed."""
    out = []
    for one in items(value, "ranges", low=1, high=10):
        fields(one, "range", required=("introduced", "fixed"))
        got = {}
        for end in ("introduced", "fixed"):
            got[end] = None if one[end] is None else version(one[end], eco, end)
        both = got["introduced"] is not None and got["fixed"] is not None
        if both and version_key(eco, got["introduced"]) >= version_key(eco, got["fixed"]):
            raise Invalid("a range must introduce a version older than the one that fixes it")
        out.append(got)
    return out


# --- request bodies ---------------------------------------------------------------------

def release(body):
    """POST /releases."""
    fields(body, "body", required=("package", "version", "day"), optional=("ecosystem",))
    eco = ecosystem(body.get("ecosystem", "plain"))
    return {"ecosystem": eco, "package": package(body["package"]),
            "version": version(body["version"], eco), "day": day(body["day"])}


def yank(body):
    """POST /yanks."""
    return release(body)


def freeze(body):
    """POST /freezes."""
    fields(body, "body", required=("deployment_id", "from", "until", "day"))
    today = day(body["day"])
    start = day(body["from"], "from")
    end = day(body["until"], "until")
    if start < today or end < start:
        raise Invalid("a freeze needs day <= from <= until")
    return {"deployment_id": ident(body["deployment_id"], "deployment_id"), "from": start,
            "until": end, "day": today}


def advisory(body):
    """POST /advisories."""
    fields(body, "body", required=("advisory_id", "package", "ranges", "severity",
                                   "likelihood", "day"), optional=("ecosystem",))
    eco = ecosystem(body.get("ecosystem", "plain"))
    return {"advisory_id": ident(body["advisory_id"], "advisory_id"), "ecosystem": eco,
            "package": package(body["package"]), "ranges": ranges(body["ranges"], eco),
            "severity": integer(body["severity"], "severity", 0, 100),
            "likelihood": integer(body["likelihood"], "likelihood", 0, 1000),
            "day": day(body["day"])}


def exploited(body):
    """POST /advisories/{id}/exploited."""
    fields(body, "body", required=("day",))
    return {"day": day(body["day"])}


def scan(body):
    """POST /deployments/{id}/scans."""
    fields(body, "body", required=("day", "packages"))
    return {"day": day(body["day"]), "packages": running(body["packages"])}


def change(body):
    """POST /deployments/{id}/changes."""
    fields(body, "body", required=("day",), optional=("criticality", "windows"))
    if "criticality" not in body and "windows" not in body:
        raise Invalid("a change needs criticality or windows")
    out = {"day": day(body["day"])}
    if "criticality" in body:
        out["criticality"] = criticality(body["criticality"])
    if "windows" in body:
        out["windows"] = windows(body["windows"])
    return out


def new_token(body):
    """POST /tokens: a team's, or the feed's or scanner's."""
    fields(body, "body", required=("token", "day"), optional=("team_id", "role"))
    if ("team_id" in body) == ("role" in body):
        raise Invalid("name exactly one of team_id and role")
    out = {"token": token(body["token"]), "day": day(body["day"])}
    if "team_id" in body:
        out["team_id"] = ident(body["team_id"], "team_id")
    else:
        if body["role"] not in ("feed", "scanner"):
            raise Invalid("role must be feed or scanner")
        out["role"] = body["role"]
    return out


def plan(body):
    """POST /plans."""
    fields(body, "body", required=("day", "slots"))
    return {"day": day(body["day"]), "slots": integer(body["slots"], "slots", 0, 1000)}


def reset(body):
    """POST /_test/reset."""
    fields(body, "body", required=("teams", "deployments", "feed_token", "scanner_token",
                                   "ops_token"))
    teams = []
    for one in items(body["teams"], "teams"):
        fields(one, "team", required=("team_id", "token"))
        teams.append({"team_id": ident(one["team_id"], "team_id"),
                      "token": token(one["token"])})
    deployments = []
    for one in items(body["deployments"], "deployments"):
        fields(one, "deployment", required=("deployment_id", "team_id", "criticality",
                                            "windows"))
        deployments.append({"deployment_id": ident(one["deployment_id"], "deployment_id"),
                            "team_id": ident(one["team_id"], "team_id"),
                            "criticality": criticality(one["criticality"]),
                            "windows": windows(one["windows"])})
    out = {"teams": teams, "deployments": deployments,
           "feed_token": token(body["feed_token"], "feed_token"),
           "scanner_token": token(body["scanner_token"], "scanner_token"),
           "ops_token": token(body["ops_token"], "ops_token")}
    team_ids = [t["team_id"] for t in teams]
    tokens = [t["token"] for t in teams] + [out["feed_token"], out["scanner_token"],
                                            out["ops_token"]]
    ids = [d["deployment_id"] for d in deployments]
    if len(set(team_ids)) != len(team_ids) or len(set(tokens)) != len(tokens) \
            or len(set(ids)) != len(ids):
        raise Invalid("ids and tokens must be unique")
    if any(d["team_id"] not in set(team_ids) for d in deployments):
        raise Invalid("a deployment names a team that is not listed")
    return out


def idempotency_key(value):
    """The Idempotency-Key header: 1 to 200 characters."""
    if value is None or not 1 <= len(value) <= MAX_KEY:
        raise Invalid("Idempotency-Key must be 1 to 200 characters")
    return value


def exposure_query(params):
    """The query of GET /exposures: `{deployment_id, limit, after}`, each optional."""
    out = {"deployment_id": None, "limit": 100, "after": None, "ecosystem": None}
    for name, values in params.items():
        if name in out and len(values) != 1:
            raise Invalid(f"{name} is given more than once")
    if "limit" in params:
        text = params["limit"][0]
        if not re.fullmatch(r"[0-9]{1,6}", text):
            raise Invalid("limit must be an integer")
        out["limit"] = integer(int(text), "limit", 1, 500)
    if "after" in params:
        parts = params["after"][0].split("/")
        if len(parts) != 2:
            raise Invalid("after must be <deployment_id>/<advisory_id>")
        out["after"] = (ident(parts[0], "after"), ident(parts[1], "after"))
    if "ecosystem" in params:
        out["ecosystem"] = ecosystem(params["ecosystem"][0])
    if "deployment_id" in params:
        out["deployment_id"] = params["deployment_id"][0]
    return out
