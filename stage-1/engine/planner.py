"""Daily patch plans (spec §10, §1 rules 3 and 4).

Rule 3: only deployments whose windows include the day, only packages they run, only to a
released version newer than the running one, at most `slots` upgrades and one per
(deployment, package). Rule 4: fewer than `slots` upgrades only when no further allowed
upgrade would close an open exposure.

`baseline_plan` is the spec's starting policy (§14). `make_plan` is the policy the service
uses: for each (deployment, package) with a closable exposure it picks the target version
with the best net value (the exposures it closes minus the ones it would open; ties go to the
newest release), then fills the slots with the most valuable pairs. Both include every
candidate pair when slots allow, which is what rule 4 asks.

An exposure's value is the loss (spec §11) it is expected to cause over the next
`HORIZON_DAYS` days if left open: its weight, rising when its fix-by day passes, and with
the chance it gets exploited taken from the advisory's `likelihood`. Pairs on deployments
whose next window is far away weigh more (`GAP_WEIGHT`), since leaving them costs longer.
Measured with world_1 quarters: about 50% less loss than the starting policy.
"""
from __future__ import annotations

import bisect
import math

from .rules import EXPLOITED_FACTOR, OVERDUE_FACTOR, in_windows, weight
from .versions import parse_version

HORIZON_DAYS = 7          # days of future loss an exposure's value counts
GAP_WEIGHT = 1.0          # extra value per day to the deployment's next window, over 6 days
EXPLOIT_MEAN_DAYS = 10.0  # assumed mean delay from publication to exploitation
NEVER = 10 ** 12          # a fix-by day that is never reached


def _gap(windows, day: int) -> int:
    """Days from `day` until the deployment's next window after it (1..7)."""
    for k in range(1, 8):
        if (day + k) % 7 in windows:
            return k
    return 7


def _exploit_chance(adv: dict, day: int, k: int) -> float:
    """Chance an advisory not exploited by `day` is exploited by `day + k`."""
    prior = adv["likelihood"] / 1000.0
    if prior >= 1.0:
        return 1.0
    still = prior * math.exp(-(day - adv["published_day"]) / EXPLOIT_MEAN_DAYS)
    return still / (still + 1 - prior) * (1 - math.exp(-k / EXPLOIT_MEAN_DAYS))


def exposure_value(crit: int, adv: dict, day: int, due: int) -> float:
    """Expected loss of an exposure over the next `HORIZON_DAYS` days if nothing changes."""
    base = crit * adv["severity"]
    exploited = adv["exploited_day"] is not None and adv["exploited_day"] <= day
    total = 0.0
    for k in range(HORIZON_DAYS):
        w = base * (OVERDUE_FACTOR if day + k > due else 1)
        if exploited:
            w *= EXPLOITED_FACTOR
        elif k:
            w *= 1 + (EXPLOITED_FACTOR - 1) * _exploit_chance(adv, day, k)
        total += w
    return total


def _newer(eng, package: str, running: str):
    """(index of the first release newer than `running`, the package's releases)."""
    releases = eng.releases.get(package, [])
    return bisect.bisect_right(releases, (parse_version(running), "￿")), releases


def candidates(eng, day: int):
    """Every (deployment, package) on a windowed deployment with an open exposure that some
    newer released version would close, with its chosen target and value:
    [(value, deployment_id, package, version)]."""
    found = []
    for deployment_id in sorted(eng.open):
        held = eng.open[deployment_id]
        dep = eng.deployments[deployment_id]
        if not held or not in_windows(day, dep["windows"]):
            continue
        crit = dep["criticality"]
        scale = 1 + GAP_WEIGHT * (_gap(dep["windows"], day) - 1) / 6
        by_package: dict[str, dict] = {}
        for advisory_id, e in held.items():
            by_package.setdefault(e["package"], {})[advisory_id] = e
        for package in sorted(by_package):
            exposures = by_package[package]
            start, releases = _newer(eng, package, dep["packages"][package])
            if start >= len(releases):
                continue
            covers = eng.covers(package)
            values = {a: exposure_value(crit, eng.advisories[a], day, e["fix_by"])
                      for a, e in exposures.items()}
            open_ids = set(exposures)
            fresh: dict[str, float] = {}     # value of an exposure the upgrade would open
            best = None                      # ((net value, index), closes something)
            closable = False
            for i in range(start, len(releases)):
                inside_ids = covers[i]
                closed = open_ids - inside_ids
                closable = closable or bool(closed)
                # sorted, so float sums do not depend on the process's hash seed
                net = sum(values[a] for a in sorted(closed))
                for a in sorted(inside_ids - open_ids):
                    if a not in fresh:
                        fresh[a] = exposure_value(crit, eng.advisories[a], day, NEVER)
                    net -= fresh[a]
                if best is None or (net, i) > best:
                    best = (net, i)          # ties go to the newest release
            if closable:
                found.append((scale * best[0], deployment_id, package,
                              releases[best[1]][1]))
    return found


def make_plan(eng, day: int, slots: int) -> list[dict]:
    """The service's plan for `day` with `slots` upgrades."""
    found = candidates(eng, day)
    found.sort(key=lambda c: (-c[0], c[1], c[2]))
    return [{"deployment_id": d, "package": p, "version": v} for _, d, p, v in found[:slots]]


def baseline_plan(eng, day: int, slots: int) -> list[dict]:
    """The starting policy of spec §14, kept to measure `make_plan` against."""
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
