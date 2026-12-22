"""Daily patch plans (stage-1 §10 and §1 rules 3-4, stage-2 Plans, Yanks and Freezes).

Rule 3: only deployments whose windows include the day and that are not frozen on it, only
packages they run, only to a released, not yanked version newer than the running one, at
most one upgrade per (deployment, package), and the upgrades take at most `slots` slots: a
`plain` upgrade takes a slot of its own, and the upgrades of one package of another
ecosystem to the same version share one slot. Rule 4: fewer slots than `slots` only when no
further allowed upgrade would close an open exposure.

`baseline_plan` is the stage-2 starting policy. `make_plan` is the service's policy:

1. For every eligible (deployment, package) with an open exposure some allowed version would
   close (a *candidate*), the net value of each allowed target version: the expected loss of
   the exposures it closes minus that of the ones it would open (`exposure_value`).
2. Options: a `plain` candidate's best version (one slot), or a group "package X of another
   ecosystem to version V" (one slot) worth the sum of what V is worth to the candidates of X
   not yet planned. Greedily take the option worth most per slot while slots remain.
3. If slots remain, every remaining candidate joins the plan (rule 4).
4. Candidates that can join an already chosen group for free do so when it helps.
"""
from __future__ import annotations

import heapq
import math

from .rules import EXPLOITED_FACTOR, OVERDUE_FACTOR, in_windows, weight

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


def eligible(eng, deployment_id: str, day: int) -> bool:
    """Rule 3 with stage 2: in the deployment's windows and not frozen on `day`."""
    return in_windows(day, eng.deployments[deployment_id]["windows"]) and \
        not eng.frozen(deployment_id, day)


def _targets(eng, deployment_id: str, key: str) -> list[int]:
    """Indexes into `eng.releases[key]` of the allowed targets: newer, not yanked."""
    releases = eng.releases.get(key, [])
    running = eng.running_key(deployment_id, key)
    gone = eng.yanked.get(key, ())
    return [i for i in range(len(releases))
            if releases[i][0] > running and releases[i][0] not in gone]


class _Pair:  # pylint: disable=too-few-public-methods
    """One candidate (deployment, package): net value per allowed target index."""
    __slots__ = ("deployment_id", "key", "nets", "closers", "best")

    def __init__(self, deployment_id, key, nets, closers):
        self.deployment_id, self.key = deployment_id, key
        self.nets = nets              # {release index: net value}
        self.closers = closers        # release indexes that close an open exposure
        self.best = max(nets, key=lambda i: (nets[i], i))   # ties go to the newest


def candidates(eng, day: int) -> list[_Pair]:
    """Every eligible (deployment, package) with an open exposure an allowed version closes."""
    found = []
    for deployment_id in sorted(eng.open):
        held = eng.open[deployment_id]
        if not held or not eligible(eng, deployment_id, day):
            continue
        dep = eng.deployments[deployment_id]
        crit = dep["criticality"]
        scale = 1 + GAP_WEIGHT * (_gap(dep["windows"], day) - 1) / 6
        by_package: dict[str, dict] = {}
        for advisory_id, e in held.items():
            by_package.setdefault(e["package"], {})[advisory_id] = e
        for key in sorted(by_package):
            targets = _targets(eng, deployment_id, key)
            if not targets:
                continue
            exposures = by_package[key]
            covers = eng.covers(key)
            values = {a: exposure_value(crit, eng.advisories[a], day, e["fix_by"])
                      for a, e in exposures.items()}
            open_ids = set(exposures)
            fresh: dict[str, float] = {}
            nets, closers = {}, []
            for i in targets:
                inside_ids = covers[i]
                closed = open_ids - inside_ids
                if closed:
                    closers.append(i)
                # sorted, so float sums do not depend on the process's hash seed
                net = sum(values[a] for a in sorted(closed))
                for a in sorted(inside_ids - open_ids):
                    if a not in fresh:
                        fresh[a] = exposure_value(crit, eng.advisories[a], day, NEVER)
                    net -= fresh[a]
                nets[i] = scale * net
            if closers:
                found.append(_Pair(deployment_id, key, nets, closers))
    return found


def make_plan(eng, day: int, slots: int) -> list[dict]:  # pylint: disable=too-many-locals,too-many-branches
    """The service's plan for `day` with `slots` slots: [{deployment_id, package (key),
    version (as released)}]."""
    pairs = candidates(eng, day)
    chosen: dict[tuple, int] = {}             # (deployment, key) -> release index
    groups: set[tuple] = set()                # (key, release index) of shared slots taken
    used = 0
    by_key: dict[str, list] = {}
    for pair in pairs:
        by_key.setdefault(pair.key, []).append(pair)

    def group_value(key, i):
        return sum(p.nets[i] for p in by_key[key]
                   if (p.deployment_id, key) not in chosen and p.nets.get(i, 0) > 0)

    def best_group(key):
        """The best (value, index) of a new shared slot for package `key`."""
        top = None
        for i in sorted({i for p in by_key[key] if (p.deployment_id, key) not in chosen
                         for i in p.nets}):
            if (key, i) in groups:
                continue
            v = group_value(key, i)
            if top is None or (v, i) > top:
                top = (v, i)
        return top

    # 2. greedy by value per slot; heap entries are re-checked when popped
    heap, stamp = [], {}
    for pair in pairs:
        if pair.key.startswith("plain/"):
            heapq.heappush(heap, (-pair.nets[pair.best], pair.deployment_id, pair.key, 0))
    for key in sorted(by_key):
        if not key.startswith("plain/"):
            stamp[key] = 0
            top = best_group(key)
            if top is not None:
                heapq.heappush(heap, (-top[0], "", key, 0))
    while heap and used < slots:
        neg, deployment_id, key, seen = heapq.heappop(heap)
        if -neg <= 0:
            break
        if deployment_id:                                   # a plain upgrade
            pair = next(p for p in by_key[key] if p.deployment_id == deployment_id)
            chosen[(deployment_id, key)] = pair.best
            used += 1
            continue
        if seen != stamp[key]:
            continue
        top = best_group(key)
        if top is None or top[0] <= 0:
            continue
        if top[0] < -neg - 1e-9:                            # worth less now: queue again
            stamp[key] += 1
            heapq.heappush(heap, (-top[0], "", key, stamp[key]))
            continue
        _, i = top
        groups.add((key, i))
        used += 1
        for p in by_key[key]:
            if (p.deployment_id, key) not in chosen and p.nets.get(i, 0) > 0:
                chosen[(p.deployment_id, key)] = i
        stamp[key] += 1
        nxt = best_group(key)
        if nxt is not None and nxt[0] > 0:
            heapq.heappush(heap, (-nxt[0], "", key, stamp[key]))

    # 3. rule 4: with a slot left, every remaining candidate joins
    rest = sorted((p for p in pairs if (p.deployment_id, p.key) not in chosen),
                  key=lambda p: (-p.nets[p.best], p.deployment_id, p.key))
    for p in rest:
        if used >= slots:
            break
        free = [i for i in p.nets if (p.key, i) in groups]
        if free and max(p.nets[i] for i in free) >= p.nets[p.best]:
            chosen[(p.deployment_id, p.key)] = max(free, key=lambda i: (p.nets[i], i))
        else:
            chosen[(p.deployment_id, p.key)] = p.best
            if not p.key.startswith("plain/"):
                groups.add((p.key, p.best))
            used += 1

    # 4. free rides: a candidate left out joins a chosen group when that helps. Planned
    # upgrades never move, so no slot is given back (which rule 4 would then claim).
    for p in pairs:
        if p.key.startswith("plain/") or (p.deployment_id, p.key) in chosen:
            continue
        free = [i for i in p.nets if (p.key, i) in groups]
        if free:
            i = max(free, key=lambda j: (p.nets[j], j))
            if p.nets[i] > 0:
                chosen[(p.deployment_id, p.key)] = i

    plan = []
    for (deployment_id, key), i in sorted(chosen.items()):
        plan.append({"deployment_id": deployment_id, "package": key,
                     "version": eng.releases[key][i][1]})
    return plan


def plan_cost(upgrades: list[dict], eng) -> int:
    """Slots a list of upgrades takes (stage-2 Plans)."""
    shared = set()
    plain = 0
    for u in upgrades:
        if u["package"].startswith("plain/"):
            plain += 1
        else:
            shared.add((u["package"], next(v for v, t in eng.releases[u["package"]]
                                           if t == u["version"])))
    return plain + len(shared)


def baseline_plan(eng, day: int, slots: int) -> list[dict]:
    """The stage-2 starting policy, kept to measure `make_plan` against."""
    rows = []
    for deployment_id in sorted(eng.open):
        if not eligible(eng, deployment_id, day):
            continue
        dep = eng.deployments[deployment_id]
        for advisory_id, e in eng.open[deployment_id].items():
            adv = eng.advisories[advisory_id]
            w = weight(dep["criticality"], adv["severity"], adv["exploited_day"], day,
                       e["fix_by"])
            rows.append((-w, deployment_id, advisory_id, e["package"]))
    rows.sort()
    plan, done, groups, used = [], set(), set(), 0
    for _, deployment_id, advisory_id, key in rows:
        if (deployment_id, key) in done:
            continue
        covers = eng.covers(key)
        for i in _targets(eng, deployment_id, key):
            if advisory_id in covers[i]:
                continue
            cost = 0 if (not key.startswith("plain/") and (key, i) in groups) else 1
            if used + cost > slots:
                continue
            used += cost
            if not key.startswith("plain/"):
                groups.add((key, i))
            done.add((deployment_id, key))
            plan.append({"deployment_id": deployment_id, "package": key,
                         "version": eng.releases[key][i][1]})
            break
    return plan
