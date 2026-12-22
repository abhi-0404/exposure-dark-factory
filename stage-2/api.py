"""The API layer: routing, callers, the order of checks, idempotency and the journal.

`App.handle(method, target, headers, body)` takes one HTTP request and returns
`(status, json_object_or_None)`. Domain rules live in `engine`; the shape of a request in
`validate`; the durable file in `journal`. One lock serialises every request, so a response
is always computed from a state that is already on disk (each state-changing request is
appended to the journal, with its response, before the response is returned).

A request is checked in this order (spec §4): token, what the caller may do, ids in the
path, the body, a repeated Idempotency-Key, stale_time, then the state the request needs.
"""
import hashlib
import json
import os
import re
import sys
import threading
from urllib.parse import parse_qs, unquote

import dashboard
import legacy_import
import validate
from engine import DomainError, Engine
from validate import Invalid

FORMAT = "exposure-journal/2"
FORMATS = ("exposure-journal/1", FORMAT)     # /1 is the stage-1 service's export

# name -> (validator of the body, status of success, how the engine carries it out)
COMMANDS = {
    "token": (validate.new_token, 200, lambda e, i, b: e.give_token(b)),
    "release": (validate.release, 201, lambda e, i, b: e.release(b)),
    "advisory": (validate.advisory, 201, lambda e, i, b: e.publish_advisory(b)),
    "exploited": (validate.exploited, 200, lambda e, i, b: e.flag_exploited(i, b)),
    "scan": (validate.scan, 200, lambda e, i, b: e.scan(i, b)),
    "change": (validate.change, 200, lambda e, i, b: e.change(i, b)),
    "plan": (validate.plan, 201, lambda e, i, b: e.plan(b)),
    "yank": (validate.yank, 200, lambda e, i, b: e.yank(b)),
    "freeze": (validate.freeze, 201, lambda e, i, b: e.freeze(b)),
}

# (method, path, name, callers allowed, kind of the id in the path)
ROUTES = [
    ("POST", "/tokens", "token", {"ops"}, None),
    ("POST", "/releases", "release", {"feed"}, None),
    ("POST", "/advisories", "advisory", {"feed"}, None),
    ("POST", "/advisories/{}/exploited", "exploited", {"feed"}, "advisory"),
    ("GET", "/advisories/{}", "get_advisory", {"ops"}, "advisory"),
    ("POST", "/deployments/{}/scans", "scan", {"scanner"}, "deployment"),
    ("GET", "/deployments/{}", "get_deployment", {"team", "ops"}, "deployment"),
    ("POST", "/deployments/{}/changes", "change", {"ops"}, "deployment"),
    ("GET", "/exposures", "exposures", {"team", "ops"}, None),
    ("POST", "/plans", "plan", {"ops"}, None),
    ("POST", "/yanks", "yank", {"feed"}, None),
    ("POST", "/freezes", "freeze", {"team", "ops"}, None),
    ("GET", "/summary", "summary", {"ops"}, None),
]
_PATTERNS = [(re.compile("/".join(re.escape(p) if p != "{}" else "([^/]+)"
                                  for p in path.split("/")) + r"\Z"), method, name, roles, kind)
             for method, path, name, roles, kind in ROUTES]


def fail(status, code, message):
    """An error response (spec §4)."""
    return status, {"error": {"code": code, "message": message}}


def refusal(error):
    """The response for a `DomainError`."""
    return fail(error.status, error.code, error.message)


def _without_plain(value):
    """`value` with every `"ecosystem": "plain"` removed: omitting it means the same."""
    if isinstance(value, dict):
        return {k: _without_plain(v) for k, v in value.items()
                if not (k == "ecosystem" and v == "plain")}
    if isinstance(value, list):
        return [_without_plain(v) for v in value]
    return value


def fingerprint(path, body):
    """What 'the same request' means for a repeated key: same path and same body. For a
    request without any other ecosystem it is the stage-1 fingerprint."""
    text = json.dumps([path, _without_plain(body)], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


class ForeignDocument(Exception):
    """A journal or import document this service did not produce."""


class State:
    """The engine plus the answers given to idempotency keys, rebuilt from journal entries."""

    def __init__(self):
        self.engine = None
        self.keys = {}          # (caller, key) -> (fingerprint, status, response)

    def apply(self, entry):
        """Apply one journal entry (a reset, or a request that was answered)."""
        kind = entry.get("t")
        if kind == "reset":
            self.engine = Engine.from_reset(validate.reset(entry["body"]))
            self.keys = {}
        elif kind == "req" and self.engine is not None:
            self._request(entry)
        else:
            raise ForeignDocument("unknown journal entry")

    def _request(self, entry):
        caller, key, print_ = entry["caller"], entry["key"], entry["fp"]
        status, resp, cmd = entry["status"], entry["resp"], entry["cmd"]
        if not (isinstance(caller, str) and isinstance(print_, str) and isinstance(status, int)
                and isinstance(resp, dict)):
            raise ForeignDocument("bad request entry")
        validate.idempotency_key(key)
        if cmd is not None:
            validator, _, run = COMMANDS[cmd["name"]]
            ident = cmd["id"]
            if ident is not None and not isinstance(ident, str):
                raise ForeignDocument("bad command id")
            run(self.engine, ident, validator(cmd["body"]))
        self.keys[(caller, key)] = (print_, status, resp)


def build(entries):
    """The state that `entries` describe. Raises on an entry that does not belong."""
    state = State()
    try:
        for entry in entries:
            if not isinstance(entry, dict):
                raise ForeignDocument("entry is not an object")
            state.apply(entry)
    except (ForeignDocument, Invalid, DomainError, KeyError, TypeError, ValueError,
            AttributeError) as exc:
        raise ForeignDocument(str(exc)) from exc
    return state


class App:
    """The service, over a journal."""

    def __init__(self, journal):
        self.journal = journal
        self.lock = threading.Lock()
        self.entries = journal.load()
        self.state = build(self.entries)

    # ---- entry point -----------------------------------------------------------------

    def handle(self, method, target, headers, body):
        """One request in, `(status, object or None)` out."""
        path, _, query = target.partition("?")
        if path == "/health":
            return (200, {"status": "ok"}) if method in ("GET", "HEAD") else \
                fail(405, "method_not_allowed", "use GET")
        if path == "/dashboard":
            if method in ("GET", "HEAD"):
                return 200, dashboard.PAGE
            return fail(405, "method_not_allowed", "use GET")
        if path.startswith("/_test/"):
            return self._transfer(method, path, body)
        found = None
        for pattern, route_method, name, roles, kind in _PATTERNS:
            match = pattern.match(path)
            if match:
                if route_method == method:
                    found = (name, roles, kind, [unquote(g) for g in match.groups()])
                    break
                found = found or False
        if not found:
            return (fail(405, "method_not_allowed", f"{method} is not allowed here")
                    if found is False else fail(404, "not_found", "no such endpoint"))
        with self.lock:
            return self._serve(found, path, query, headers, body)

    # ---- the ordered checks ----------------------------------------------------------

    def _serve(self, route, path, query, headers, raw):
        name, roles, kind, ids = route
        engine = self.state.engine
        caller = self._caller(engine, headers)
        if caller is None:
            return fail(401, "unauthenticated", "missing or unknown token")
        role = caller.split(":", 1)[0]
        if role not in roles:
            return fail(403, "forbidden", f"{role} may not do this")
        ident = ids[0] if ids else None
        if kind == "advisory" and not engine.has_advisory(ident):
            return fail(404, "not_found", f"no advisory {ident}")
        if kind == "deployment" and not self._visible(engine, caller, ident):
            return fail(404, "not_found", f"no deployment {ident}")
        if name in COMMANDS:
            return self._command(name, caller, path, ident, headers, raw)
        return self._read(name, caller, ident, query)

    @staticmethod
    def _caller(engine, headers):
        if engine is None:
            return None
        parts = (headers.get("authorization") or "").split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        return engine.caller_for_token(parts[1].strip())

    @staticmethod
    def _visible(engine, caller, deployment_id):
        team = engine.deployment_team(deployment_id)
        return team is not None and (not caller.startswith("team:") or caller == f"team:{team}")

    def _command(self, name, caller, path, ident, headers, raw):
        validator, success, run = COMMANDS[name]
        engine = self.state.engine
        try:
            sent = validate.decode(raw)
            body = validator(sent)
            key = validate.idempotency_key(headers.get("idempotency-key"))
        except Invalid as exc:
            return fail(422, "validation_failed", str(exc))
        print_ = fingerprint(path, sent)
        seen = self.state.keys.get((caller, key))
        if seen is not None:
            if seen[0] != print_:
                return fail(409, "idempotency_key_reuse",
                            "that Idempotency-Key was used for a different request")
            return seen[1], seen[2]
        cmd = {"name": name, "id": ident, "body": body}
        try:
            engine.check_day(body["day"])
            if name == "freeze" and not self._visible(engine, caller, body["deployment_id"]):
                raise DomainError(404, "not_found", f"no deployment {body['deployment_id']}")
            status, resp = success, run(engine, ident, body)
        except DomainError as exc:
            status, resp = refusal(exc)
            cmd = None
        self._record({"t": "req", "caller": caller, "key": key, "fp": print_,
                      "status": status, "resp": resp, "cmd": cmd})
        return status, resp

    def _record(self, entry):
        """Make the entry durable, and remember the response for a repeat of the key."""
        try:
            self.journal.append(entry)
        except Exception as exc:  # pylint: disable=broad-except
            # The engine already holds a state the disk does not: restart from the disk.
            print(f"journal write failed: {exc!r}", file=sys.stderr, flush=True)
            os._exit(70)  # pylint: disable=protected-access
        self.entries.append(entry)
        self.state.keys[(entry["caller"], entry["key"])] = (entry["fp"], entry["status"],
                                                            entry["resp"])

    def _read(self, name, caller, ident, query):
        engine = self.state.engine
        if name == "summary":
            return 200, engine.summary()
        if name == "get_advisory":
            return 200, engine.get_advisory(ident)
        if name == "get_deployment":
            return 200, engine.get_deployment(ident)
        params = parse_qs(query, keep_blank_values=True)
        wanted = params.get("deployment_id")
        if wanted and len(wanted) == 1 and not self._visible(engine, caller, wanted[0]):
            return fail(404, "not_found", f"no deployment {wanted[0]}")
        try:
            asked = validate.exposure_query(params)
        except Invalid as exc:
            return fail(422, "validation_failed", str(exc))
        if asked["deployment_id"] is not None and not self._visible(
                engine, caller, asked["deployment_id"]):
            return fail(404, "not_found", f"no deployment {asked['deployment_id']}")
        team = caller.split(":", 1)[1] if caller.startswith("team:") else None
        return 200, engine.exposures(team, asked["deployment_id"], asked["after"],
                                     asked["limit"], asked["ecosystem"])

    # ---- /_test/ ---------------------------------------------------------------------

    def _transfer(self, method, path, raw):
        routes = {"/_test/reset": "POST", "/_test/import": "POST", "/_test/export": "GET"}
        if path not in routes:
            return fail(404, "not_found", "no such endpoint")
        if routes[path] != method:
            return fail(405, "method_not_allowed", f"use {routes[path]}")
        with self.lock:
            if path == "/_test/export":
                return 200, {"format": FORMAT, "entries": self.entries}
            try:
                document = validate.decode(raw)
                if path == "/_test/reset":
                    entries = [{"t": "reset", "body": validate.reset(document)}]
                else:
                    validate.fields(document, "document", required=("format", "entries"))
                    if document["format"] not in FORMATS:
                        raise Invalid("not a document this service produced")
                    entries = validate.items(document["entries"], "entries")
                    if document["format"] == legacy_import.LEGACY_FORMAT:
                        entries = legacy_import.convert(document)
                state = build(entries)
            except ValueError as exc:         # a stage-1 document that is not one
                return fail(422, "validation_failed", str(exc))
            except (Invalid, ForeignDocument) as exc:
                return fail(422, "validation_failed", str(exc))
            self.journal.rewrite(entries)
            self.entries, self.state = entries, state
            return 204, None
