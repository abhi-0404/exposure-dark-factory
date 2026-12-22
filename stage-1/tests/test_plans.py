"""§1 rules 1, 3, 4 and §10 plans; plan quality on small cases (§14)."""
import pytest

from conftest import OPS, err, ok


def vt(v):
    return tuple(int(x) for x in v.split("."))


def inside(v, ranges):
    return any((r["introduced"] is None or vt(v) >= vt(r["introduced"])) and
               (r["fixed"] is None or vt(v) < vt(r["fixed"])) for r in ranges)


def check_rules(svc, plan, day, slots, releases):
    """Rules 3 and 4 against what the service reports; `releases` {package: [versions]}."""
    assert plan["day"] == day and plan["slots"] == slots
    ups = plan["upgrades"]
    assert len(ups) <= slots
    deps = {}
    for d in ("d1", "d2", "d3"):
        deps[d] = ok(svc.get(f"/deployments/{d}", OPS))["deployment"]
    done = set()
    for u in ups:
        dep = deps[u["deployment_id"]]
        assert day % 7 in dep["windows"], u
        running = {p["package"]: p["version"] for p in dep["packages"]}
        assert u["package"] in running, u
        assert u["version"] in releases[u["package"]], u
        assert vt(u["version"]) > vt(running[u["package"]]), u
        assert (u["deployment_id"], u["package"]) not in done, u
        done.add((u["deployment_id"], u["package"]))
    if len(ups) < slots:
        for e in svc.all_exposures(limit=500):
            if (e["deployment_id"], e["package"]) in done:
                continue
            if day % 7 not in deps[e["deployment_id"]]["windows"]:
                continue
            ranges = ok(svc.get(f"/advisories/{e['advisory_id']}", OPS))["advisory"]["ranges"]
            closers = [v for v in releases.get(e["package"], [])
                       if vt(v) > vt(e["version"]) and not inside(v, ranges)]
            assert not closers, f"rule 4: {e} could be closed by {closers} with slots left"


REL = {"libz": ["1.0.0", "1.1.0", "1.2.0", "1.10.0"]}


def test_plan_shape_and_one_per_day(libz):
    ok(libz.advise(), 201)
    ok(libz.scan(packages={"libz": "1.0.0"}), 200)
    p = ok(libz.plan(day=0, slots=12), 201)["plan"]
    assert p["day"] == 0 and p["slots"] == 12
    assert [{k: u[k] for k in ("deployment_id", "package", "version")} for u in
            p["upgrades"]] in ([{"deployment_id": "d1", "package": "libz", "version": "1.2.0"}],
                               [{"deployment_id": "d1", "package": "libz",
                                 "version": "1.10.0"}])
    check_rules(libz, p, 0, 12, REL)
    err(libz.plan(day=0, slots=3), 409, "already_planned")
    ok(libz.plan(day=1, slots=3), 201)


def test_plan_changes_nothing_a_deployment_runs(libz):
    ok(libz.advise(), 201)
    ok(libz.scan(packages={"libz": "1.0.0"}), 200)
    before = ok(libz.get("/deployments/d1", OPS))
    ok(libz.plan(day=0, slots=5), 201)
    assert ok(libz.get("/deployments/d1", OPS)) == before
    assert len(libz.all_exposures()) == 1


@pytest.mark.parametrize("slots", [-1, 1001, 1.5, "2", None, True])
def test_bad_slots_is_422(svc, slots):
    err(svc.post("/plans", {"day": 0, "slots": slots}, OPS), 422, "validation_failed")
    ok(svc.plan(day=0, slots=0), 201)           # nothing stored


def test_bad_plan_body_is_422(svc):
    err(svc.post("/plans", {"day": 0}, OPS), 422, "validation_failed")
    err(svc.post("/plans", {"slots": 1}, OPS), 422, "validation_failed")
    err(svc.post("/plans", {"day": 0, "slots": 1, "x": 0}, OPS), 422, "validation_failed")


def test_slots_bounds(libz):
    ok(libz.advise(), 201)
    ok(libz.scan(packages={"libz": "1.0.0"}), 200)
    assert ok(libz.plan(day=0, slots=0), 201)["plan"]["upgrades"] == []
    p = ok(libz.plan(day=3, slots=1000), 201)["plan"]
    check_rules(libz, p, 3, 1000, REL)
    assert len(p["upgrades"]) == 1


def test_stale_plan(svc):
    ok(svc.plan(day=5, slots=1), 201)
    err(svc.plan(day=4, slots=1), 409, "stale_time")


def test_plan_respects_windows(libz):
    ok(libz.advise(), 201)
    for d in ("d1", "d2", "d3"):
        ok(libz.scan(d, packages={"libz": "1.0.0"}), 200)
    p = ok(libz.plan(day=2, slots=10), 201)["plan"]           # only d3 (every day)
    assert {u["deployment_id"] for u in p["upgrades"]} == {"d3"}
    check_rules(libz, p, 2, 10, REL)
    p = ok(libz.plan(day=7, slots=10), 201)["plan"]           # 7 mod 7 = 0: d1, d3
    assert {u["deployment_id"] for u in p["upgrades"]} == {"d1", "d3"}
    check_rules(libz, p, 7, 10, REL)
    p = ok(libz.plan(day=8, slots=10), 201)["plan"]           # 8 mod 7 = 1: d2, d3
    assert {u["deployment_id"] for u in p["upgrades"]} == {"d2", "d3"}


def test_change_of_windows_applies_to_later_plans(libz):
    ok(libz.advise(), 201)
    ok(libz.scan("d2", packages={"libz": "1.0.0"}), 200)
    ok(libz.change("d2", day=2, windows=[2]), 200)
    p = ok(libz.plan(day=2, slots=5), 201)["plan"]
    assert [u["deployment_id"] for u in p["upgrades"]] == ["d2"]
    p = ok(libz.plan(day=8, slots=5), 201)["plan"]           # 8 mod 7 = 1: old window
    assert p["upgrades"] == []


def test_no_upgrade_when_no_closing_release(svc):
    ok(svc.release(version="1.0.0"), 201)
    ok(svc.release(version="1.1.0"), 201)
    ok(svc.advise(ranges=[{"introduced": None, "fixed": "2.0.0"}]), 201)
    ok(svc.scan("d3", packages={"libz": "1.0.0"}), 200)
    p = ok(svc.plan(day=0, slots=5), 201)["plan"]
    check_rules(svc, p, 0, 5, {"libz": ["1.0.0", "1.1.0"]})
    for u in p["upgrades"]:                                  # rule 3 still applies
        assert u["version"] == "1.1.0"


def test_rule4_every_closable_exposure_gets_an_upgrade(libz):
    ok(libz.release(package="libq", version="2.0.0"), 201)
    ok(libz.release(package="libq", version="2.1.0"), 201)
    ok(libz.advise("A1"), 201)
    ok(libz.advise("A2", package="libq", ranges=[{"introduced": None, "fixed": "2.1.0"}]), 201)
    ok(libz.advise("A3", ranges=[{"introduced": None, "fixed": None}]), 201)   # unfixable
    for d in ("d1", "d2", "d3"):
        ok(libz.scan(d, packages={"libz": "1.0.0", "libq": "2.0.0"}), 200)
    rel = {**REL, "libq": ["2.0.0", "2.1.0"]}
    p = ok(libz.plan(day=0, slots=50), 201)["plan"]
    check_rules(libz, p, 0, 50, rel)
    got = {(u["deployment_id"], u["package"]) for u in p["upgrades"]}
    assert {("d1", "libz"), ("d1", "libq"), ("d3", "libz"), ("d3", "libq")} <= got


def test_plan_never_more_than_slots(libz):
    ok(libz.release(package="libq", version="2.0.0"), 201)
    ok(libz.release(package="libq", version="2.1.0"), 201)
    ok(libz.advise("A1"), 201)
    ok(libz.advise("A2", package="libq", ranges=[{"introduced": None, "fixed": "2.1.0"}]), 201)
    for d in ("d1", "d2", "d3"):
        ok(libz.scan(d, packages={"libz": "1.0.0", "libq": "2.0.0"}), 200)
    rel = {**REL, "libq": ["2.0.0", "2.1.0"]}
    for day, slots in ((0, 1), (1, 2), (3, 3)):
        p = ok(libz.plan(day=day, slots=slots), 201)["plan"]
        assert len(p["upgrades"]) == slots
        check_rules(libz, p, day, slots, rel)


def test_closing_version_outside_every_range(libz):
    """1.1.0 and 1.2.0 are both inside A1's two ranges: only 1.10.0 closes it."""
    ok(libz.advise(ranges=[{"introduced": "1.0.0", "fixed": "1.1.0"},
                           {"introduced": "1.1.0", "fixed": "1.3.0"}]), 201)
    ok(libz.scan("d3", packages={"libz": "1.0.0"}), 200)
    p = ok(libz.plan(day=0, slots=1), 201)["plan"]
    assert [(u["deployment_id"], u["version"]) for u in p["upgrades"]] == [("d3", "1.10.0")]


def test_quality_heaviest_exposure_first(libz):
    """One slot, three exposures; the plan should close the heaviest (d2 crit 5, exploited)."""
    ok(libz.advise("A1", severity=50), 201)
    ok(libz.flag("A1", day=0), 200)
    ok(libz.scan("d2", packages={"libz": "1.0.0"}), 200)
    ok(libz.scan("d3", packages={"libz": "1.0.0"}), 200)
    p = ok(libz.plan(day=1, slots=1), 201)["plan"]       # 1 mod 7: d2 [1], d3 all
    assert [u["deployment_id"] for u in p["upgrades"]] == ["d2"]


def test_quality_one_upgrade_closing_two_beats_one(libz):
    """Upgrading d3 libz to 1.10.0 closes A1 and A2; A3 on libq alone is lighter."""
    ok(libz.release(package="libq", version="1.0.0"), 201)
    ok(libz.release(package="libq", version="1.1.0"), 201)
    ok(libz.advise("A1", severity=40, ranges=[{"introduced": None, "fixed": "1.2.0"}]), 201)
    ok(libz.advise("A2", severity=40, ranges=[{"introduced": "1.0.0", "fixed": "1.10.0"}]), 201)
    ok(libz.advise("A3", package="libq", severity=60,
                   ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(libz.scan("d3", packages={"libz": "1.0.0", "libq": "1.0.0"}), 200)
    p = ok(libz.plan(day=2, slots=1), 201)["plan"]
    assert [(u["package"], u["version"]) for u in p["upgrades"]] == [("libz", "1.10.0")]
