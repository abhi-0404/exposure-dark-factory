"""The Exposure domain state and its operations (stage-1 §3-§11 and stage-2), with no HTTP
and no storage.

A package is its ecosystem and its name together; inside the engine it is keyed by the
string `"<ecosystem>/<name>"`, which sorts by ecosystem name, then package name. Versions
are compared by `version_key`; records keep the text as the request wrote it.

The api layer validates request shapes and ids before calling in; the engine raises
`DomainError` for the state checks (404/409). Every mutator is deterministic, so replaying
the same accepted calls rebuilds the same state. Not thread-safe: callers serialise access.
"""
from __future__ import annotations

import bisect

from . import planner
from .rules import fix_by, weight
from .versions import compile_ranges, inside, version_key


class DomainError(Exception):
    """A refusal with an HTTP status and an error code from the spec."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def package_key(row: dict) -> str:
    """The engine's key of the package a request row names (default ecosystem `plain`)."""
    return f"{row.get('ecosystem') or 'plain'}/{row['package']}"


def split_key(key: str) -> dict:
    ecosystem, package = key.split("/", 1)
    return {"ecosystem": ecosystem, "package": package}


def ecosystem_of(key: str) -> str:
    return key.split("/", 1)[0]


class Engine:  # pylint: disable=too-many-instance-attributes,too-many-public-methods
    """All state of one service."""

    def __init__(self):
        self.day = 0
        self.teams: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}           # live token -> caller
        self.caller_tokens: dict[str, str] = {}    # caller -> live token
        self.used_tokens: set[str] = set()         # every token any caller holds or has held
        self.deployments: dict[str, dict] = {}
        self.releases: dict[str, list] = {}        # package key -> sorted [(vkey, text)]
        self.released: dict[str, dict] = {}        # package key -> {vkey: text as released}
        self.yanked: dict[str, set] = {}           # package key -> {vkey}
        self.advisories: dict[str, dict] = {}
        self.adv_by_package: dict[str, list] = {}  # package key -> [advisory_id]
        self.runners: dict[str, set] = {}          # package key -> deployments running it
        self.open: dict[str, dict] = {}            # deployment -> advisory -> exposure
        self.freezes: dict[str, list] = {}         # deployment -> [(from, until)]
        self.plans: dict[int, dict] = {}
        self._compiled: dict[str, list] = {}       # advisory -> compiled ranges
        self._sorted_keys: list | None = None      # cache of open (deployment, advisory)
        self._covers: dict[str, list] = {}         # package key -> per release frozenset(adv)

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

    def _release_text(self, key: str, text: str) -> tuple:
        """(vkey, text as released) of a released version the same as `text`, or 409."""
        vkey = version_key(ecosystem_of(key), text)
        found = self.released.get(key, {}).get(vkey)
        if vkey is None or found is None:
            raise DomainError(409, "unknown_release",
                              f"{key.replace('/', ' ')} {text} is not released")
        return vkey, found

    # ---- feed ----------------------------------------------------------------------------

    def release(self, body: dict) -> dict:
        """POST /releases (spec §6): a version the same as a released one is already out."""
        key, text, day = package_key(body), body["version"], body["day"]
        self.check_day(day)
        vkey = version_key(ecosystem_of(key), text)
        if vkey in self.released.get(key, {}):
            raise DomainError(409, "already_released",
                              f"{key.replace('/', ' ')} {text} is already released")
        bisect.insort(self.releases.setdefault(key, []), (vkey, text))
        self.released.setdefault(key, {})[vkey] = text
        self._covers.pop(key, None)
        self._accept(day)
        return {"release": {**split_key(key), "version": text, "day": day}}

    def yank(self, body: dict) -> dict:
        """POST /yanks (stage 2): no plan upgrades to the release from now on."""
        key, day = package_key(body), body["day"]
        self.check_day(day)
        vkey, text = self._release_text(key, body["version"])
        if vkey in self.yanked.get(key, ()):
            raise DomainError(409, "already_yanked",
                              f"{key.replace('/', ' ')} {text} is already yanked")
        self.yanked.setdefault(key, set()).add(vkey)
        self._accept(day)
        return {"yank": {**split_key(key), "version": text, "day": day}}

    def publish_advisory(self, body: dict) -> dict:
        """POST /advisories (spec §7): opens exposures of deployments already running it."""
        advisory_id, day = body["advisory_id"], body["day"]
        self.check_day(day)
        if advisory_id in self.advisories:
            raise DomainError(409, "already_exists", f"advisory {advisory_id} exists")
        key = package_key(body)
        self.advisories[advisory_id] = {
            "advisory_id": advisory_id, **split_key(key),
            "ranges": [{"introduced": r["introduced"], "fixed": r["fixed"]}
                       for r in body["ranges"]],
            "severity": body["severity"], "likelihood": body["likelihood"],
            "published_day": day, "exploited_day": None, "key": key}
        compiled = compile_ranges(body["ranges"], ecosystem_of(key))
        self._compiled[advisory_id] = compiled
        self.adv_by_package.setdefault(key, []).append(advisory_id)
        self._covers.pop(key, None)
        for deployment_id in sorted(self.runners.get(key, ())):
            text = self.deployments[deployment_id]["packages"][key]
            if inside(version_key(ecosystem_of(key), text), compiled):
                self._open(deployment_id, advisory_id, key, text, day)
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
            key = package_key(row)
            self._release_text(key, row["version"])
            running[key] = row["version"]
        dep = self.deployments[deployment_id]
        for key in dep["packages"]:
            self.runners[key].discard(deployment_id)
        dep["packages"] = running
        dep["last_scan_day"] = day
        for key in running:
            self.runners.setdefault(key, set()).add(deployment_id)
        held = self.open[deployment_id]
        holding: dict[str, tuple] = {}
        for key, text in running.items():
            v = version_key(ecosystem_of(key), text)
            for advisory_id in self.adv_by_package.get(key, ()):
                if inside(v, self._compiled[advisory_id]):
                    holding[advisory_id] = (key, text)
        for advisory_id in [a for a in held if a not in holding]:
            del held[advisory_id]
            self._sorted_keys = None
        for advisory_id, (key, text) in holding.items():
            if advisory_id in held:
                held[advisory_id]["version"] = text
            else:
                self._open(deployment_id, advisory_id, key, text, day)
        self._accept(day)
        return {"deployment": self.deployment_view(deployment_id)}

    def _open(self, deployment_id, advisory_id, key, text, day) -> None:
        severity = self.advisories[advisory_id]["severity"]
        self.open[deployment_id][advisory_id] = {
            "package": key, "version": text, "opened_day": day,
            "fix_by": fix_by(day, severity)}
        self._sorted_keys = None

    # ---- ops and teams -------------------------------------------------------------------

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

    def freeze(self, body: dict) -> dict:
        """POST /freezes (stage 2): no plan upgrades the deployment from `from` to `until`."""
        day = body["day"]
        self.check_day(day)
        deployment_id = body["deployment_id"]
        if deployment_id not in self.deployments:
            raise DomainError(404, "not_found", f"no deployment {deployment_id}")
        self.freezes.setdefault(deployment_id, []).append((body["from"], body["until"]))
        self._accept(day)
        return {"freeze": {"deployment_id": deployment_id, "from": body["from"],
                           "until": body["until"], "day": day}}

    def frozen(self, deployment_id: str, day: int) -> bool:
        return any(lo <= day <= hi for lo, hi in self.freezes.get(deployment_id, ()))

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
        """POST /plans (spec §10, stage-2 Plans)."""
        day, slots = body["day"], body["slots"]
        self.check_day(day)
        if day in self.plans:
            raise DomainError(409, "already_planned", f"day {day} already has a plan")
        upgrades = planner.make_plan(self, day, slots)
        plan = {"day": day, "slots": slots, "upgrades": [
            {"deployment_id": u["deployment_id"], **split_key(u["package"]),
             "version": u["version"]} for u in upgrades]}
        self.plans[day] = plan
        self._accept(day)
        return {"plan": plan}

    # ---- reads ---------------------------------------------------------------------------

    def deployment_view(self, deployment_id: str) -> dict:
        dep = self.deployments[deployment_id]
        return {"deployment_id": deployment_id, "team_id": dep["team_id"],
                "criticality": dep["criticality"], "windows": list(dep["windows"]),
                "packages": [{**split_key(k), "version": dep["packages"][k]}
                             for k in sorted(dep["packages"])],
                "last_scan_day": dep["last_scan_day"]}

    def get_deployment(self, deployment_id: str) -> dict:
        return {"deployment": self.deployment_view(deployment_id)}

    def advisory_view(self, advisory_id: str) -> dict:
        a = self.advisories[advisory_id]
        return {"advisory_id": advisory_id, "ecosystem": a["ecosystem"],
                "package": a["package"], "ranges": [dict(r) for r in a["ranges"]],
                "severity": a["severity"], "likelihood": a["likelihood"],
                "published_day": a["published_day"], "exploited_day": a["exploited_day"]}

    def get_advisory(self, advisory_id: str) -> dict:
        return {"advisory": self.advisory_view(advisory_id)}

    def exposure_view(self, deployment_id: str, advisory_id: str) -> dict:
        e = self.open[deployment_id][advisory_id]
        return {"deployment_id": deployment_id, "advisory_id": advisory_id,
                **split_key(e["package"]), "version": e["version"],
                "opened_day": e["opened_day"], "fix_by": e["fix_by"],
                "exploited": self.advisories[advisory_id]["exploited_day"] is not None,
                "overdue": self.day > e["fix_by"]}

    def _keys(self) -> list:
        if self._sorted_keys is None:
            self._sorted_keys = sorted((d, a) for d, held in self.open.items() for a in held)
        return self._sorted_keys

    def exposures(self, team_id: str | None = None, deployment_id: str | None = None,  # pylint: disable=too-many-arguments,too-many-positional-arguments
                  after: tuple | None = None, limit: int = 100,
                  ecosystem: str | None = None) -> dict:
        """GET /exposures (spec §9). `team_id` limits to a team's deployments (None: all);
        `after` is (deployment_id, advisory_id); `ecosystem` limits to that ecosystem's
        packages. Ids are assumed checked by the api layer."""
        keys = self._keys()
        start = 0 if after is None else bisect.bisect_right(keys, tuple(after))
        prefix = None if not ecosystem else f"{ecosystem}/"
        rows, more = [], False
        for i in range(start, len(keys)):
            d, a = keys[i]
            if deployment_id is not None and d != deployment_id:
                if d > deployment_id:
                    break
                continue
            if team_id is not None and self.deployments[d]["team_id"] != team_id:
                continue
            if prefix is not None and not self.open[d][a]["package"].startswith(prefix):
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

    def covers(self, key: str) -> list:
        """For each release of package `key` (in version order), the advisories containing
        it."""
        found = self._covers.get(key)
        if found is None:
            advisories = self.adv_by_package.get(key, ())
            found = [frozenset(a for a in advisories if inside(v, self._compiled[a]))
                     for v, _ in self.releases.get(key, ())]
            self._covers[key] = found
        return found

    def running_key(self, deployment_id: str, key: str) -> tuple:
        """The version key of what a deployment runs of package `key`."""
        return version_key(ecosystem_of(key), self.deployments[deployment_id]["packages"][key])
