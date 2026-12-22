"""Whole stage-2 quarters through the challenge's simulator (world_2.py): every rule holds
every day (slots counted per stage 2, yanks, freezes), the service's account matches the
world's, every answer is inside 1 s, and the quarter's loss is below the stage-2 starting
policy's on the same quarter.

The starting policy's loss is computed by playing the same quarter against an in-process
model that plans with the stage-2 starting policy."""
import os
import pathlib
import sys

import pytest

from conftest import URL

WORLD_DIR = pathlib.Path(os.environ.get(
    "EXPOSURE_WORLD_DIR",
    pathlib.Path(__file__).resolve().parents[5] /
    "starfield-buildathon-2026/challenges/exposure/test"))
sys.path.insert(0, str(WORLD_DIR))
sim = pytest.importorskip("world_2")
w1 = pytest.importorskip("world_1")

SEEDS = [int(s) for s in os.environ.get("EXPOSURE_SEEDS", "31").split(",")]


class Policy:
    """In-process model of a stage-2 service planning with the stage-2 starting policy.
    Inputs are the simulator's, so it assumes they are valid."""

    def __init__(self):
        self.calls, self.slowest = 0, 0.0

    def close(self):
        pass

    def reset(self, body):
        self.deps = {d["deployment_id"]: dict(d) for d in body["deployments"]}
        self.running = {d: {} for d in self.deps}          # d -> {(eco, pkg): version}
        self.releases, self.yanked, self.frozen = {}, {}, {}
        self.adv, self.by_pkg, self.open, self.day = {}, {}, {}, 0

    @staticmethod
    def key(row):
        return (row.get("ecosystem", "plain"), row["package"])

    def _sync(self, dep):
        holding = {}
        for key, v in self.running[dep].items():
            for a in self.by_pkg.get(key, ()):
                if sim.inside(key[0], v, a["ranges"]):
                    holding[a["advisory_id"]] = (key, v)
        for k in [k for k in self.open if k[0] == dep and k[1] not in holding]:
            del self.open[k]
        for aid, (key, v) in holding.items():
            if (dep, aid) in self.open:
                self.open[(dep, aid)]["version"] = v
            else:
                self.open[(dep, aid)] = {"key": key, "version": v, "opened_day": self.day,
                                         "fix_by": sim.fix_by(self.day,
                                                              self.adv[aid]["severity"])}

    def post(self, path, token, body, key):
        self.day = max(self.day, body["day"])
        parts = path.strip("/").split("/")
        if parts[0] == "releases":
            self.releases.setdefault(self.key(body), []).append(body["version"])
            return 201, {}
        if parts[0] == "advisories" and len(parts) == 1:
            a = self.adv[body["advisory_id"]] = {**body, "exploited_day": None}
            self.by_pkg.setdefault(self.key(body), []).append(a)
            for dep in self.deps:
                if self.key(body) in self.running[dep]:
                    self._sync(dep)
            return 201, {}
        if parts[0] == "advisories":
            self.adv[parts[1]]["exploited_day"] = body["day"]
            return 200, {}
        if parts[0] == "deployments" and parts[2] == "scans":
            self.running[parts[1]] = {self.key(p): p["version"] for p in body["packages"]}
            self._sync(parts[1])
            return 200, {}
        if parts[0] == "deployments":
            self.deps[parts[1]].update({k: v for k, v in body.items() if k != "day"})
            return 200, {}
        if parts[0] == "tokens":
            return 200, {}
        if parts[0] == "yanks":
            self.yanked.setdefault(self.key(body), []).append(body["version"])
            return 200, {}
        if parts[0] == "freezes":
            self.frozen.setdefault(body["deployment_id"], []).append((body["from"],
                                                                      body["until"]))
            return 201, {}
        if parts[0] == "plans":
            return 201, {"plan": {"day": body["day"], "slots": body["slots"],
                                  "upgrades": self.plan(body["day"], body["slots"])}}
        raise AssertionError(path)

    def plan(self, day, slots):
        rows = []
        for (dep, aid), e in self.open.items():
            d = self.deps[dep]
            if day % 7 not in d["windows"] or any(a <= day <= b
                                                  for a, b in self.frozen.get(dep, ())):
                continue
            a = self.adv[aid]
            w = sim.weight(d["criticality"], a["severity"], a["exploited_day"], day, e["fix_by"])
            rows.append((-w, dep, aid))
        rows.sort()
        ups, done, groups, taken = [], set(), set(), 0
        for _, dep, aid in rows:
            e = self.open[(dep, aid)]
            eco, pkg = e["key"]
            if (dep, e["key"]) in done:
                continue
            gone = self.yanked.get(e["key"], ())
            cands = sorted((v for v in self.releases.get(e["key"], ())
                            if sim.order(eco, v) > sim.order(eco, e["version"])
                            and not sim.inside(eco, v, self.adv[aid]["ranges"])
                            and not any(sim.same(eco, v, y) for y in gone)),
                           key=lambda v: sim.order(eco, v))
            for v in cands:
                group = (eco, pkg, sim.order(eco, v))
                cost = 0 if eco != "plain" and group in groups else 1
                if taken + cost <= slots:
                    taken += cost
                    groups.add(group)
                    done.add((dep, e["key"]))
                    ups.append({"deployment_id": dep, "ecosystem": eco, "package": pkg,
                                "version": v})
                    break
        return ups

    def get(self, path, token, **params):
        rows = [{"deployment_id": d, "advisory_id": a, "ecosystem": e["key"][0],
                 "package": e["key"][1], "version": e["version"],
                 "opened_day": e["opened_day"], "fix_by": e["fix_by"],
                 "exploited": self.adv[a]["exploited_day"] is not None,
                 "overdue": self.day > e["fix_by"]}
                for (d, a), e in sorted(self.open.items())]
        return {"exposures": rows, "has_more": False}


def baseline_loss(quarter):
    world = sim.World(quarter, Policy(), 2)
    world.play()
    return world.result.loss


@pytest.mark.parametrize("seed", SEEDS)
def test_quarter_rules_account_and_loss_below_policy(seed):
    start = baseline_loss(sim.make_quarter(seed))
    quarter = sim.make_quarter(seed)
    service = sim.Http(URL)
    try:
        world = sim.World(quarter, service, 2)
        world.play()
        sim.audit(world)
        loss = world.result.loss
    finally:
        service.close()
    print(f"seed {seed}: loss {loss} vs starting policy {start} "
          f"({100 * (start - loss) / start:.1f}% better), slowest {service.slowest:.3f}s, "
          f"{service.calls} calls")
    assert loss < start, f"loss {loss} not below the starting policy's {start}"
