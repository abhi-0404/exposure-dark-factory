"""Daily patch plans (spec §10, §1 rules 3 and 4).

Rule 3: only deployments whose windows include the day, only packages they run, only to a
released version newer than the running one, at most `slots` upgrades and one per
(deployment, package). Rule 4: fewer than `slots` upgrades only when no further allowed
upgrade would close an open exposure.

`baseline_plan` is the spec's starting policy (§14). `make_plan` is the policy the service
uses: for each (deployment, package) with a closable exposure it picks the target version
with the best net value (exposures it closes minus exposures it would open), then fills the
slots with the most valuable pairs. Both include every candidate pair when slots allow, which
is what rule 4 asks.
"""
from __future__ import annotations

import bisect
import math

from .rules import EXPLOITED_FACTOR, in_windows, weight

# Tunables of the value estimate (see `_value`).
HORIZON_CAP = 7          # days of avoided loss counted for a deployment's next window
EXPLOIT_MEAN_DAYS = 10.0  # assumed mean delay from publication to exploitation


def _gap(windows, day: int) -> int:
    """Days from `day` until the deployment's next window after it (1..7)."""
    for k in range(1, 8):
        if (day + k) % 7 in windows:
            return k
    return 7


def _expected_weight(eng, crit, adv, day, due, k) -> float:
    """Expected weight of an exposure `k` days after `day` if nothing changes."""
    d = day + k
    w = crit * adv["severity"] * (5 if d > due else 1)
    exploited = adv["exploited_day"]
    if exploited is not None and exploited <= day:
        return w * EXPLOITED_FACTOR
    if k == 0:
        return w
    # Not exploited yet: chance it is by day d, from the published likelihood.
    prior = adv["likelihood"] / 1000.0
    age = day - adv["published_day"]
    still = prior * math.exp(-age / EXPLOIT_MEAN_DAYS)
    cond = still / (still + 1 - prior) if still + 1 - prior > 0 else 1.0
    p = cond * (1 - math.exp(-k / EXPLOIT_MEAN_DAYS))
    del eng
    return w * (1 + (EXPLOITED_FACTOR - 1) * p)


def _value(eng, crit, advisory_id, day, due, horizon) -> float:
    """Loss avoided over `horizon` days by having this exposure closed today."""
    adv = eng.advisories[advisory_id]
    return sum(_expected_weight(eng, crit, adv, day, due, k) for k in range(horizon))


def _newer(eng, package: str, running: str):
    """(index of the first newer release, releases) for `package` above `running`."""
    releases = eng.releases.get(package, [])
    running_v = next((v for v, t in releases if t == running), None)
    if running_v is None:
        from .versions import parse_version  # pylint: disable=import-outside-toplevel
        running_v = parse_version(running)
    start = bisect.bisect_right(releases, (running_v, "￿"))
    return start, releases


def candidates(eng, day: int, horizon_mode: str = "gap"):
    """Every (deployment, package) on a windowed deployment with an open exposure that some
    newer released version would close, with its best target and value:
    [(value, deployment_id, package, version)]."""
    found = []
    for deployment_id in sorted(eng.open):
        held = eng.open[deployment_id]
        if not held:
            continue
        dep = eng.deployments[deployment_id]
        if not in_windows(day, dep["windows"]):
            continue
        crit = dep["criticality"]
        horizon = 1 if horizon_mode == "today" else min(HORIZON_CAP, _gap(dep["windows"], day))
        by_package: dict[str, dict] = {}
        for advisory_id, e in held.items():
            by_package.setdefault(e["package"], {})[advisory_id] = e
        for package in sorted(by_package):
            exposures = by_package[package]
            start, releases = _newer(eng, package, dep["packages"][package])
            if start >= len(releases):
                continue
            covers = eng.covers(package)
            values = {a: _value(eng, crit, a, day, e["fix_by"], horizon)
                      for a, e in exposures.items()}
            open_ids = set(exposures)
            best = None
            closable = False
            for i in range(start, len(releases)):
                inside_ids = covers[i]
                closed = open_ids - inside_ids
                if closed:
                    closable = True
                gain = sum(values[a] for a in closed)
                for a in inside_ids:
                    if a not in open_ids:
                        adv = eng.advisories[a]
                        gain -= _value(eng, crit, a, day, day + 10 ** 9, horizon)
                        del adv
                key = (gain, i)        # ties go to the newest release
                if best is None or key > best[0]:
                    best = (key, releases[i][1])
            if closable:
                found.append((best[0][0], deployment_id, package, best[1]))
    return found


def make_plan(eng, day: int, slots: int) -> list[dict]:
    """The service's plan for `day` with `slots` upgrades."""
    found = candidates(eng, day)
    found.sort(key=lambda c: (-c[0], c[1], c[2]))
    return [{"deployment_id": d, "package": p, "version": v} for _, d, p, v in found[:slots]]


def baseline_plan(eng, day: int, slots: int) -> list[dict]:
    """The starting policy of spec §14."""
    rows = []
    for deployment_id in sorted(eng.open):
        dep = eng.deployments[deployment_id]
        if not in_windows(day, dep["windows"]):
            continue
        for advisory_id, e in eng.open[deployment_id].items():
            start, releases = _newer(eng, e["package"], e["version"])
            covers = eng.covers(e["package"])
            target = next((releases[i][1] for i in range(start, len(releases))
                           if advisory_id not in covers[i]), None)
            if target is None:
                continue
            adv = eng.advisories[advisory_id]
            w = weight(dep["criticality"], adv["severity"], adv["exploited_day"], day,
                       e["fix_by"])
            rows.append((-w, deployment_id, advisory_id, e["package"], target))
    rows.sort()
    plan, done = [], set()
    for _, deployment_id, _, package, target in rows:
        if len(plan) >= slots:
            break
        if (deployment_id, package) in done:
            continue
        done.add((deployment_id, package))
        plan.append({"deployment_id": deployment_id, "package": package, "version": target})
    return plan
