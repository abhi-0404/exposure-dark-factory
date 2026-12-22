"""The Exposure domain state and its operations (spec §3-§11), with no HTTP and no storage.

The api layer validates request shapes and ids before calling in; the engine raises
`DomainError` for the state checks (404/409). Every mutator is deterministic, so replaying
the same accepted calls rebuilds the same state. Not thread-safe: callers serialise access.
"""
from __future__ import annotations

import bisect

from . import planner
from .rules import fix_by, weight
from .versions import compile_ranges, inside, parse_version

EXPORT_FORMAT = "exposure-engine/1"


class DomainError(Exception):
    """A refusal with an HTTP status and an error code from the spec."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class Engine:  # pylint: disable=too-many-instance-attributes,too-many-public-methods
    """All state of one service."""

    def __init__(self):
        self.day = 0
        self.teams: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}           # live token -> caller
        self.caller_tokens: dict[str, str] = {}    # caller -> live token
        self.used_tokens: set[str] = set()         # every token any caller holds or has held
        self.deployments: dict[str, dict] = {}
        self.releases: dict[str, list] = {}        # package -> sorted [(tuple, text)]
        self.release_days: dict[tuple, int] = {}   # (package, version) -> day
        self.advisories: dict[str, dict] = {}
        self.adv_by_package: dict[str, list] = {}  # package -> [advisory_id] in publish order
        self.runners: dict[str, set] = {}          # package -> deployments running it
        self.open: dict[str, dict] = {}            # deployment -> advisory -> exposure
        self.plans: dict[int, dict] = {}
        self._compiled: dict[str, list] = {}       # advisory -> compiled ranges
        self._sorted_keys: list | None = None      # cache of open (deployment, advisory)
        self._covers: dict[str, list] = {}         # package -> per release frozenset(adv)

    # ---- construction --------------------------------------------------------------------

    @classmethod
    def from_reset(cls, body: dict) -> "Engine":
        """A fresh engine from a validated `POST /_test/reset` body (spec §4)."""
        eng = cls()
        for team in body["teams"]:
            eng.teams[team["team_id"]] = {"team_id": team["team_id"]}
            eng._grant(f"team:{team['team_id']}", team["token"])
        for role in ("feed", "scanner", "ops"):
            eng._grant(role, body[f"{role}_token"])
        for dep in body["deployments"]:
            eng.deployments[dep["deployment_id"]] = {
                "deployment_id": dep["deployment_id"], "team_id": dep["team_id"],
                "criticality": dep["criticality"], "windows": list(dep["windows"]),
                "packages": {}, "last_scan_day": None}
            eng.open[dep["deployment_id"]] = {}
        return eng

    def _grant(self, caller: str, token: str) -> None:
        old = self.caller_tokens.get(caller)
        if old is not None:
            self.tokens.pop(old, None)
        self.tokens[token] = caller
        self.caller_tokens[caller] = token
        self.used_tokens.add(token)

    # ---- lookups for the api layer -------------------------------------------------------

    def caller_for_token(self, token: str) -> str | None:
        """"feed", "scanner", "ops", "team:<team_id>", or None for an unknown token."""
        return self.tokens.get(token)

    def has_deployment(self, deployment_id: str) -> bool:
        return deployment_id in self.deployments

    def deployment_team(self, deployment_id: str) -> str | None:
        dep = self.deployments.get(deployment_id)
        return None if dep is None else dep["team_id"]

    def has_advisory(self, advisory_id: str) -> bool:
        return advisory_id in self.advisories

    def has_team(self, team_id: str) -> bool:
        return team_id in self.teams

    def check_day(self, day: int) -> None:
        """Spec §3: a day lower than the highest accepted one is `409 stale_time`."""
        if day < self.day:
            raise DomainError(409, "stale_time",
                              f"day {day} is before the highest accepted day {self.day}")

    def _accept(self, day: int) -> None:
        self.day = max(self.day, day)

    # ---- feed ----------------------------------------------------------------------------

    def release(self, body: dict) -> dict:
        """POST /releases (spec §6)."""
        package, text, day = body["package"], body["version"], body["day"]
        self.check_day(day)
        if (package, text) in self.release_days:
            raise DomainError(409, "already_released", f"{package} {text} is already released")
        bisect.insort(self.releases.setdefault(package, []), (parse_version(text), text))
        self.release_days[(package, text)] = day
        self._covers.pop(package, None)
        self._accept(day)
        return {"release": {"package": package, "version": text, "day": day}}

    def publish_advisory(self, body: dict) -> dict:
        """POST /advisories (spec §7): opens exposures of deployments already running it."""
        advisory_id, day = body["advisory_id"], body["day"]
        self.check_day(day)
        if advisory_id in self.advisories:
            raise DomainError(409, "already_exists", f"advisory {advisory_id} exists")
        package = body["package"]
        self.advisories[advisory_id] = {
            "advisory_id": advisory_id, "package": package,
            "ranges": [{"introduced": r["introduced"], "fixed": r["fixed"]}
                       for r in body["ranges"]],
            "severity": body["severity"], "likelihood": body["likelihood"],
            "published_day": day, "exploited_day": None}
        compiled = compile_ranges(body["ranges"])
        self._compiled[advisory_id] = compiled
        self.adv_by_package.setdefault(package, []).append(advisory_id)
        self._covers.pop(package, None)
        for deployment_id in sorted(self.runners.get(package, ())):
            text = self.deployments[deployment_id]["packages"][package]
            if inside(parse_version(text), compiled):
                self._open(deployment_id, advisory_id, package, text, day)
        self._accept(day)
        return {"advisory": self.advisory_view(advisory_id)}

    def flag_exploited(self, advisory_id: str, body: dict) -> dict:
        """POST /advisories/{id}/exploited (spec §7)."""
        day = body["day"]
        self.check_day(day)
        advisory = self.advisories[advisory_id]
        if advisory["exploited_day"] is not None:
            raise DomainError(409, "already_exploited", f"{advisory_id} is already exploited")
        advisory["exploited_day"] = day
        self._accept(day)
        return {"advisory": self.advisory_view(advisory_id)}

    # ---- scanner -------------------------------------------------------------------------

    def scan(self, deployment_id: str, body: dict) -> dict:
        """POST /deployments/{id}/scans (spec §8): replaces what the deployment runs."""
        day = body["day"]
        self.check_day(day)
        running: dict[str, str] = {}
        for row in body["packages"]:
            if (row["package"], row["version"]) not in self.release_days:
                raise DomainError(409, "unknown_release",
                                  f"{row['package']} {row['version']} is not released")
            running[row["package"]] = row["version"]
        dep = self.deployments[deployment_id]
        for package in dep["packages"]:
            self.runners[package].discard(deployment_id)
        dep["packages"] = running
        dep["last_scan_day"] = day
        for package in running:
            self.runners.setdefault(package, set()).add(deployment_id)
        held = self.open[deployment_id]
        holding: dict[str, tuple] = {}
        for package, text in running.items():
            v = parse_version(text)
            for advisory_id in self.adv_by_package.get(package, ()):
                if inside(v, self._compiled[advisory_id]):
                    holding[advisory_id] = (package, text)
        for advisory_id in [a for a in held if a not in holding]:
            del held[advisory_id]
            self._sorted_keys = None
        for advisory_id, (package, text) in holding.items():
            if advisory_id in held:
                held[advisory_id]["version"] = text
            else:
                self._open(deployment_id, advisory_id, package, text, day)
        self._accept(day)
        return {"deployment": self.deployment_view(deployment_id)}

    def _open(self, deployment_id, advisory_id, package, text, day) -> None:
        severity = self.advisories[advisory_id]["severity"]
        self.open[deployment_id][advisory_id] = {
            "package": package, "version": text, "opened_day": day,
            "fix_by": fix_by(day, severity)}
        self._sorted_keys = None

    # ---- ops -----------------------------------------------------------------------------

    def change(self, deployment_id: str, body: dict) -> dict:
        """POST /deployments/{id}/changes (spec §8)."""
        day = body["day"]
        self.check_day(day)
        dep = self.deployments[deployment_id]
        if "criticality" in body:
            dep["criticality"] = body["criticality"]
        if "windows" in body:
            dep["windows"] = list(body["windows"])
        self._accept(day)
        return {"deployment": self.deployment_view(deployment_id)}

    def give_token(self, body: dict) -> dict:
        """POST /tokens (spec §5): body names `role` (feed|scanner) or `team_id`."""
        day = body["day"]
        self.check_day(day)
        if "team_id" in body:
            if body["team_id"] not in self.teams:
                raise DomainError(404, "not_found", f"no team {body['team_id']}")
            caller, shown = f"team:{body['team_id']}", {"team_id": body["team_id"]}
        else:
            caller, shown = body["role"], {"role": body["role"]}
        if body["token"] in self.used_tokens:
            raise DomainError(409, "token_taken", "that token is or was in use")
        self._grant(caller, body["token"])
        self._accept(day)
        return {"token": {**shown, "day": day}}

    def plan(self, body: dict) -> dict:
        """POST /plans (spec §10)."""
        day, slots = body["day"], body["slots"]
        self.check_day(day)
        if day in self.plans:
            raise DomainError(409, "already_planned", f"day {day} already has a plan")
        upgrades = planner.make_plan(self, day, slots)
        plan = {"day": day, "slots": slots, "upgrades": upgrades}
        self.plans[day] = plan
        self._accept(day)
        return {"plan": plan}

    # ---- reads ---------------------------------------------------------------------------

    def deployment_view(self, deployment_id: str) -> dict:
        dep = self.deployments[deployment_id]
        return {"deployment_id": deployment_id, "team_id": dep["team_id"],
                "criticality": dep["criticality"], "windows": list(dep["windows"]),
                "packages": [{"package": p, "version": dep["packages"][p]}
                             for p in sorted(dep["packages"])],
                "last_scan_day": dep["last_scan_day"]}

    def get_deployment(self, deployment_id: str) -> dict:
        return {"deployment": self.deployment_view(deployment_id)}

    def advisory_view(self, advisory_id: str) -> dict:
        a = self.advisories[advisory_id]
        return {"advisory_id": advisory_id, "package": a["package"],
                "ranges": [dict(r) for r in a["ranges"]], "severity": a["severity"],
                "likelihood": a["likelihood"], "published_day": a["published_day"],
                "exploited_day": a["exploited_day"]}

    def get_advisory(self, advisory_id: str) -> dict:
        return {"advisory": self.advisory_view(advisory_id)}

    def exposure_view(self, deployment_id: str, advisory_id: str) -> dict:
        e = self.open[deployment_id][advisory_id]
        return {"deployment_id": deployment_id, "advisory_id": advisory_id,
                "package": e["package"], "version": e["version"],
                "opened_day": e["opened_day"], "fix_by": e["fix_by"],
                "exploited": self.advisories[advisory_id]["exploited_day"] is not None,
                "overdue": self.day > e["fix_by"]}

    def _keys(self) -> list:
        if self._sorted_keys is None:
            self._sorted_keys = sorted((d, a) for d, held in self.open.items() for a in held)
        return self._sorted_keys

    def exposures(self, team_id: str | None = None, deployment_id: str | None = None,
                  after: tuple | None = None, limit: int = 100) -> dict:
        """GET /exposures (spec §9). `team_id` limits to a team's deployments (None: all);
        `after` is (deployment_id, advisory_id). Ids are assumed checked by the api layer."""
        keys = self._keys()
        start = 0 if after is None else bisect.bisect_right(keys, tuple(after))
        rows, more = [], False
        for i in range(start, len(keys)):
            d, a = keys[i]
            if deployment_id is not None and d != deployment_id:
                if d > deployment_id:
                    break
                continue
            if team_id is not None and self.deployments[d]["team_id"] != team_id:
                continue
            if len(rows) == limit:
                more = True
                break
            rows.append(self.exposure_view(d, a))
        return {"exposures": rows, "has_more": more}

    def summary(self) -> dict:
        """GET /summary (spec §11) as of the highest accepted day."""
        day, count, overdue, exploited, risk = self.day, 0, 0, 0, 0
        for d, held in self.open.items():
            crit = self.deployments[d]["criticality"]
            for a, e in held.items():
                adv = self.advisories[a]
                count += 1
                overdue += day > e["fix_by"]
                exploited += adv["exploited_day"] is not None
                risk += weight(crit, adv["severity"], adv["exploited_day"], day, e["fix_by"])
        return {"day": day, "open_exposures": count, "overdue": overdue,
                "exploited_open": exploited, "risk": risk}

    # ---- helpers for the planner ---------------------------------------------------------

    def covers(self, package: str) -> list:
        """For each release of `package` (in version order), the advisories containing it."""
        found = self._covers.get(package)
        if found is None:
            advisories = self.adv_by_package.get(package, ())
            found = [frozenset(a for a in advisories if inside(v, self._compiled[a]))
                     for v, _ in self.releases.get(package, ())]
            self._covers[package] = found
        return found

    # ---- state transfer ------------------------------------------------------------------

    def export_state(self) -> dict:
        """A JSON-able document `import_state` restores exactly (spec §13)."""
        return {
            "format": EXPORT_FORMAT, "day": self.day, "teams": sorted(self.teams),
            "tokens": dict(self.tokens), "used_tokens": sorted(self.used_tokens),
            "deployments": {d: {**dep, "windows": list(dep["windows"]),
                                "packages": dict(dep["packages"])}
                            for d, dep in self.deployments.items()},
            "releases": [[p, v, d] for (p, v), d in self.release_days.items()],
            "advisories": [self.advisory_view(a) for p in self.adv_by_package
                           for a in self.adv_by_package[p]],
            "open": [[d, a, e["package"], e["version"], e["opened_day"], e["fix_by"]]
                     for d, held in self.open.items() for a, e in held.items()],
            "plans": [self.plans[d] for d in sorted(self.plans)],
        }

    @classmethod
    def import_state(cls, doc: dict) -> "Engine":
        """Restore from `export_state`; raises ValueError for any other document."""
        try:
            return cls._import(doc)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as error:
            raise ValueError(f"not an exported state: {error}") from None

    @classmethod
    def _import(cls, doc: dict) -> "Engine":  # pylint: disable=too-many-locals
        if not isinstance(doc, dict) or doc.get("format") != EXPORT_FORMAT:
            raise ValueError("unknown format")
        eng = cls()
        eng.day = _int(doc["day"])
        eng.teams = {t: {"team_id": t} for t in doc["teams"] if isinstance(t, str)}
        for token, caller in doc["tokens"].items():
            if not isinstance(token, str) or not isinstance(caller, str):
                raise ValueError("bad token")
            eng.tokens[token] = caller
            eng.caller_tokens[caller] = token
        eng.used_tokens = {t for t in doc["used_tokens"] if isinstance(t, str)}
        eng.used_tokens |= set(eng.tokens)
        for d, dep in doc["deployments"].items():
            eng.deployments[d] = {
                "deployment_id": d, "team_id": str(dep["team_id"]),
                "criticality": _int(dep["criticality"]), "windows": [_int(w) for w in
                                                                     dep["windows"]],
                "packages": {str(p): str(v) for p, v in dep["packages"].items()},
                "last_scan_day": None if dep["last_scan_day"] is None
                else _int(dep["last_scan_day"])}
            eng.open[d] = {}
            for p in eng.deployments[d]["packages"]:
                eng.runners.setdefault(p, set()).add(d)
        for p, v, d in doc["releases"]:
            parsed = parse_version(v)
            if parsed is None:
                raise ValueError("bad release")
            bisect.insort(eng.releases.setdefault(p, []), (parsed, v))
            eng.release_days[(p, v)] = _int(d)
        for a in doc["advisories"]:
            aid = a["advisory_id"]
            eng.advisories[aid] = {
                "advisory_id": aid, "package": a["package"],
                "ranges": [{"introduced": r["introduced"], "fixed": r["fixed"]}
                           for r in a["ranges"]],
                "severity": _int(a["severity"]), "likelihood": _int(a["likelihood"]),
                "published_day": _int(a["published_day"]),
                "exploited_day": None if a["exploited_day"] is None
                else _int(a["exploited_day"])}
            eng._compiled[aid] = compile_ranges(a["ranges"])
            if any(lo is None and r["introduced"] is not None or
                   hi is None and r["fixed"] is not None
                   for (lo, hi), r in zip(eng._compiled[aid], a["ranges"])):
                raise ValueError("bad range")
            eng.adv_by_package.setdefault(a["package"], []).append(aid)
        for d, a, p, v, opened, due in doc["open"]:
            if d not in eng.deployments or a not in eng.advisories:
                raise ValueError("bad exposure")
            eng.open[d][a] = {"package": p, "version": v, "opened_day": _int(opened),
                              "fix_by": _int(due)}
        for plan in doc["plans"]:
            eng.plans[_int(plan["day"])] = {
                "day": _int(plan["day"]), "slots": _int(plan["slots"]),
                "upgrades": [{"deployment_id": u["deployment_id"], "package": u["package"],
                              "version": u["version"]} for u in plan["upgrades"]]}
        return eng


def _int(value) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("not an integer")
    return value
