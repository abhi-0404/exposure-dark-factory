"""Whole quarters through the challenge's own simulator (world_1.py): every rule holds every
day, the service's account matches the world's, every answer is inside 1 s, and the quarter's
loss is below the starting policy's (§14) on the same quarter.

The starting policy's loss is computed here by playing the same quarter against an in-process
model that plans with the §14 policy."""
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
sim = pytest.importorskip("world_1")

SEEDS = [int(s) for s in os.environ.get("EXPOSURE_SEEDS", "11,12,13").split(",")]


class Policy:
    """In-process model of a stage-1 service that plans with the §14 starting policy. Inputs are
    the simulator's, so it assumes they are valid."""

    def __init__(self):
        self.calls, self.slowest = 0, 0.0

    def close(self):
        pass

    def reset(self, body):
        self.deps = {d["deployment_id"]: dict(d) for d in body["deployments"]}
        self.running = {d: {} for d in self.deps}
        self.releases, self.adv, self.open, self.day = {}, {}, {}, 0
        self.by_pkg = {}

    def _sync(self, dep):
        holding = {}
        for pkg, v in self.running[dep].items():
            for a in self.by_pkg.get(pkg, ()):
                if sim.inside(v, a["ranges"]):
                    holding[a["advisory_id"]] = (pkg, v)
        for key in [k for k in self.open if k[0] == dep and k[1] not in holding]:
            del self.open[key]
        for aid, (pkg, v) in holding.items():
            if (dep, aid) in self.open:
                self.open[(dep, aid)]["version"] = v
            else:
                self.open[(dep, aid)] = {"package": pkg, "version": v, "opened_day": self.day,
                                         "fix_by": sim.fix_by(self.day,
                                                              self.adv[aid]["severity"])}

    def post(self, path, token, body, key):
        self.day = max(self.day, body["day"])
        parts = path.strip("/").split("/")
        if parts[0] == "releases":
            self.releases.setdefault(body["package"], []).append(body["version"])
            return 201, {"release": body}
        if parts[0] == "advisories" and len(parts) == 1:
            a = self.adv[body["advisory_id"]] = {**body, "exploited_day": None}
            self.by_pkg.setdefault(a["package"], []).append(a)
            for dep in self.deps:
                if a["package"] in self.running[dep]:
                    self._sync(dep)
            return 201, {}
        if parts[0] == "advisories":
            self.adv[parts[1]]["exploited_day"] = body["day"]
            return 200, {}
        if parts[0] == "deployments" and parts[2] == "scans":
            self.running[parts[1]] = {p["package"]: p["version"] for p in body["packages"]}
            self._sync(parts[1])
            return 200, {}
        if parts[0] == "deployments":
            self.deps[parts[1]].update({k: v for k, v in body.items() if k != "day"})
            return 200, {}
        if parts[0] == "tokens":
            return 200, {}
        if parts[0] == "plans":
            return 201, {"plan": {"day": body["day"], "slots": body["slots"],
                                  "upgrades": self.plan(body["day"], body["slots"])}}
        raise AssertionError(path)

    def plan(self, day, slots):
        rows = []
        for (dep, aid), e in self.open.items():
            d = self.deps[dep]
            if day % 7 not in d["windows"]:
                continue
            a = self.adv[aid]
            newer = sorted((v for v in self.releases.get(e["package"], [])
                            if sim.version(v) > sim.version(e["version"])), key=sim.version)
            closers = [v for v in newer if not sim.inside(v, a["ranges"])]
            if not closers:
                continue
            w = sim.weight(d["criticality"], a["severity"], a["exploited_day"], day, e["fix_by"])
            rows.append((-w, dep, aid, e["package"], closers[0]))
        rows.sort()
        ups, done = [], set()
        for _, dep, _, pkg, v in rows:
            if len(ups) >= slots:
                break
            if (dep, pkg) not in done:
                done.add((dep, pkg))
                ups.append({"deployment_id": dep, "package": pkg, "version": v})
        return ups

    def get(self, path, token, **params):
        rows = [{"deployment_id": d, "advisory_id": a, "package": e["package"],
                 "version": e["version"], "opened_day": e["opened_day"], "fix_by": e["fix_by"],
                 "exploited": self.adv[a]["exploited_day"] is not None,
                 "overdue": self.day > e["fix_by"]}
                for (d, a), e in sorted(self.open.items())]
        return {"exposures": rows, "has_more": False}


def baseline_loss(quarter):
    world = sim.World(quarter, Policy())
    world.play()
    return world.result.loss


@pytest.mark.parametrize("seed", SEEDS)
def test_quarter_rules_account_and_loss_below_policy(seed):
    quarter = sim.make_quarter(seed)
    start = baseline_loss(sim.make_quarter(seed))
    service = sim.Http(URL)
    try:
        world = sim.World(quarter, service)
        world.play()
        sim.audit(world)
        loss = world.result.loss
    finally:
        service.close()
    print(f"seed {seed}: loss {loss} vs starting policy {start} "
          f"({100 * (start - loss) / start:.1f}% better), slowest {service.slowest:.3f}s, "
          f"{service.calls} calls")
    assert loss < start, f"loss {loss} not below the starting policy's {start}"


@pytest.mark.skipif(os.environ.get("EXPOSURE_LARGE") != "1", reason="set EXPOSURE_LARGE=1")
def test_largest_quarter_within_time():
    sizes = sim.largest()
    quarter = sim.make_quarter(99, **sizes)
    service = sim.Http(URL)
    try:
        world = sim.World(quarter, service)
        world.play()
        sim.audit(world)
    finally:
        service.close()
    print(f"largest: loss {world.result.loss}, slowest {service.slowest:.3f}s")
    assert service.slowest < 1.0
