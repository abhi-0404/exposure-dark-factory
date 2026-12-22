"""Stage 2: ecosystems, versions, same versions, records as written, slots, yanks, freezes."""
import os
import pathlib
import sys

import pytest

from conftest import FEED, OPS, SCANNER, T1, T2, err, ok
from versions_data import INVALID, ORDERED, SAME, VALID

sys.path.insert(0, str(pathlib.Path(os.environ.get(
    "EXPOSURE_WORLD_DIR", pathlib.Path(__file__).resolve().parents[5] /
    "starfield-buildathon-2026/challenges/exposure/test"))))
w2 = pytest.importorskip("world_2")

ECOS = ("plain", "wren", "heron", "crane")


def adv(svc, aid="A1", eco="plain", package="libz", ranges=None, **kw):
    return svc.advise(aid, package=package, ecosystem=eco,
                      ranges=ranges or [{"introduced": None, "fixed": None}], **kw)


# ---- ecosystem field ------------------------------------------------------------------------

@pytest.mark.parametrize("eco", ["pip", "Plain", "", "PLAIN", 1, True, ["plain"]])
def test_unknown_ecosystem_is_422_everywhere(svc, eco):
    ok(svc.release(version="1.0.0"), 201)
    err(svc.post("/releases", {"ecosystem": eco, "package": "libz", "version": "1.0.0",
                               "day": 0}, FEED), 422, "validation_failed")
    err(svc.post("/advisories", {"advisory_id": "A1", "ecosystem": eco, "package": "libz",
                                 "ranges": [{"introduced": None, "fixed": None}],
                                 "severity": 1, "likelihood": 1, "day": 0}, FEED),
        422, "validation_failed")
    err(svc.post("/deployments/d1/scans", {"day": 0, "packages": [
        {"ecosystem": eco, "package": "libz", "version": "1.0.0"}]}, SCANNER),
        422, "validation_failed")
    err(svc.post("/yanks", {"ecosystem": eco, "package": "libz", "version": "1.0.0", "day": 0},
                 FEED), 422, "validation_failed")
    err(svc.exposures(ecosystem=eco if isinstance(eco, str) else str(eco)), 422,
        "validation_failed")


@pytest.mark.parametrize("eco", ECOS)
def test_records_carry_ecosystem(svc, eco):
    v = {"plain": "1.0.0", "wren": "1.0.0+b.1", "heron": "1.0.0rc1", "crane": "0:1.0-1"}[eco]
    r = ok(svc.release(version=v, ecosystem=eco, day=1), 201)
    assert r == {"release": {"ecosystem": eco, "package": "libz", "version": v, "day": 1}}
    up = {"plain": "2.0.0", "wren": "2.0.0", "heron": "2.0", "crane": "2.0-1"}[eco]
    ok(svc.release(version=up, ecosystem=eco, day=1), 201)
    ranges = [{"introduced": v, "fixed": up}]
    a = ok(adv(svc, eco=eco, ranges=ranges, severity=95, day=1), 201)["advisory"]
    assert (a["ecosystem"], a["package"], a["ranges"]) == (eco, "libz", ranges)
    assert ok(svc.get("/advisories/A1", OPS))["advisory"]["ecosystem"] == eco
    d = ok(svc.scan("d1", day=2, packages={f"{eco}/libz": v}))["deployment"]
    assert d["packages"] == [{"ecosystem": eco, "package": "libz", "version": v}]
    e = svc.all_exposures()
    assert [(x["ecosystem"], x["package"], x["version"]) for x in e] == [(eco, "libz", v)]
    ok(svc.change("d1", day=2, windows=[2]), 200)
    p = ok(svc.plan(day=2, slots=5), 201)["plan"]
    assert [(u["deployment_id"], u["ecosystem"], u["package"]) for u in p["upgrades"]] == \
        [("d1", eco, "libz")]


def test_missing_ecosystem_means_plain(svc):
    ok(svc.release(version="1.0.0"), 201)
    err(svc.release(version="1.0.0", ecosystem="plain"), 409, "already_released")
    ok(svc.advise("A1", ranges=[{"introduced": None, "fixed": None}]), 201)
    ok(svc.scan("d1", packages={"libz": "1.0.0"}), 200)
    e = svc.all_exposures()
    assert len(e) == 1 and e[0]["ecosystem"] == "plain"
    err(svc.post("/deployments/d1/scans", {"day": 0, "packages": [
        {"package": "libz", "version": "1.0.0"},
        {"ecosystem": "plain", "package": "libz", "version": "1.0.0"}]}, SCANNER),
        422, "validation_failed")


def test_same_name_in_two_ecosystems_are_two_packages(svc):
    ok(svc.release(version="1.0.0", ecosystem="wren"), 201)
    ok(svc.release(version="1.0.0", ecosystem="plain"), 201)
    err(svc.scan("d1", packages={"crane/libz": "1.0.0"}), 409, "unknown_release")
    ok(adv(svc, eco="wren"), 201)
    d = ok(svc.scan("d1", packages={"wren/libz": "1.0.0", "plain/libz": "1.0.0"}))["deployment"]
    assert [p["ecosystem"] for p in d["packages"]] == ["plain", "wren"]
    e = svc.all_exposures()
    assert [(x["ecosystem"], x["advisory_id"]) for x in e] == [("wren", "A1")]


def test_packages_ordered_by_ecosystem_then_name(svc):
    for eco, pkg, v in (("wren", "a", "1.0.0"), ("crane", "z", "1"), ("plain", "m", "1.0.0"),
                        ("heron", "b", "1"), ("crane", "b", "1"), ("plain", "libz", "1.0.0")):
        ok(svc.release(package=pkg, version=v, ecosystem=eco), 201)
    d = ok(svc.scan("d1", packages={"wren/a": "1.0.0", "crane/z": "1", "plain/m": "1.0.0",
                                    "heron/b": "1", "crane/b": "1", "plain/libz": "1.0.0"})
           )["deployment"]
    assert [(p["ecosystem"], p["package"]) for p in d["packages"]] == [
        ("crane", "b"), ("crane", "z"), ("heron", "b"), ("plain", "libz"), ("plain", "m"),
        ("wren", "a")]


# ---- versions -------------------------------------------------------------------------------

@pytest.mark.parametrize("eco,older,newer", ORDERED)
def test_version_order(svc, eco, older, newer):
    ok(svc.release(version=older, ecosystem=eco), 201)
    ok(svc.release(version=newer, ecosystem=eco), 201)
    ok(adv(svc, eco=eco, ranges=[{"introduced": None, "fixed": newer}]), 201)
    ok(svc.scan("d1", packages={f"{eco}/libz": older}), 200)
    ok(svc.scan("d3", packages={f"{eco}/libz": newer}), 200)
    assert [e["deployment_id"] for e in svc.all_exposures()] == ["d1"]
    # and the plan (d3 windows every day, d1 on day 0) upgrades d1 to `newer` only
    p = ok(svc.plan(day=0, slots=5), 201)["plan"]
    assert [(u["deployment_id"], u["version"]) for u in p["upgrades"]] == [("d1", newer)]


@pytest.mark.parametrize("eco,older,newer", [o for o in ORDERED if o[0] != "plain"])
def test_range_bounds_use_the_order(svc, eco, older, newer):
    ok(svc.release(version=older, ecosystem=eco), 201)
    ok(adv(svc, eco=eco, ranges=[{"introduced": older, "fixed": newer}]), 201)
    err(adv(svc, "A2", eco=eco, ranges=[{"introduced": newer, "fixed": older}]), 422,
        "validation_failed")
    ok(svc.scan("d1", packages={f"{eco}/libz": older}), 200)
    assert len(svc.all_exposures()) == 1


@pytest.mark.parametrize("eco,a,b", SAME)
def test_same_version_written_two_ways(svc, eco, a, b):
    ok(svc.release(version=a, ecosystem=eco), 201)
    err(svc.release(version=b, ecosystem=eco), 409, "already_released")
    d = ok(svc.scan("d1", packages={f"{eco}/libz": b}))["deployment"]
    assert d["packages"][0]["version"] == b                    # kept as the scan wrote it
    err(adv(svc, eco=eco, ranges=[{"introduced": a, "fixed": b}]), 422, "validation_failed")
    ok(adv(svc, eco=eco, ranges=[{"introduced": a, "fixed": None}]), 201)
    assert [e["version"] for e in svc.all_exposures()] == [b]
    y = ok(svc.yank(version=b, ecosystem=eco), 200)["yank"]
    assert (y["ecosystem"], y["package"], y["version"]) == (eco, "libz", a)
    err(svc.yank(version=a, ecosystem=eco), 409, "already_yanked")


def test_exposure_version_follows_latest_scan_spelling(svc):
    ok(svc.release(version="2.0", ecosystem="heron"), 201)
    ok(adv(svc, eco="heron", severity=95), 201)
    ok(svc.scan("d1", day=1, packages={"heron/libz": "2.0"}), 200)
    ok(svc.scan("d1", day=3, packages={"heron/libz": "2.0.0"}), 200)
    e = svc.all_exposures()
    assert [(x["version"], x["opened_day"], x["fix_by"]) for x in e] == [("2.0.0", 1, 8)]


@pytest.mark.parametrize("eco,v", [(e, v) for e, vs in VALID.items() for v in vs])
def test_valid_versions(svc, eco, v):
    assert ok(svc.release(version=v, ecosystem=eco), 201)["release"]["version"] == v


@pytest.mark.parametrize("eco,v", [(e, v) for e, vs in INVALID.items() for v in vs])
def test_invalid_versions_are_422(svc, eco, v):
    err(svc.release(version=v, ecosystem=eco), 422, "validation_failed")
    err(adv(svc, eco=eco, ranges=[{"introduced": None, "fixed": v}]), 422, "validation_failed")
    err(svc.post("/deployments/d1/scans", {"day": 0, "packages": [
        {"ecosystem": eco, "package": "libz", "version": v}]}, SCANNER), 422,
        "validation_failed")
    err(svc.yank(version=v, ecosystem=eco), 422, "validation_failed")


@pytest.mark.parametrize("eco,v", [("plain", "1.0"), ("plain", "1!1.0.0"),
                                   ("wren", "1.0"), ("heron", "1.0-1"), ("crane", "a")])
def test_version_of_another_ecosystem_is_422(svc, eco, v):
    err(svc.release(version=v, ecosystem=eco), 422, "validation_failed")


# ---- exposures filter -----------------------------------------------------------------------

def test_exposures_filter_by_ecosystem(svc):
    for eco in ECOS:
        v = {"plain": "1.0.0", "wren": "1.0.0", "heron": "1", "crane": "1"}[eco]
        ok(svc.release(version=v, ecosystem=eco), 201)
        ok(adv(svc, f"A-{eco}", eco=eco), 201)
    ok(svc.scan("d1", packages={"plain/libz": "1.0.0", "wren/libz": "1.0.0",
                                "heron/libz": "1", "crane/libz": "1"}), 200)
    ok(svc.scan("d2", packages={"heron/libz": "1"}), 200)
    assert len(svc.all_exposures()) == 5
    for eco in ECOS:
        rows = svc.all_exposures(ecosystem=eco)
        assert {r["ecosystem"] for r in rows} == {eco}
        assert len(rows) == (2 if eco == "heron" else 1)
    rows = svc.all_exposures(ecosystem="heron", limit=1)
    assert [(r["deployment_id"]) for r in rows] == ["d1"]
    rows = svc.all_exposures(ecosystem="heron", after="d1/A-heron")
    assert [(r["deployment_id"]) for r in rows] == ["d2"]
    assert svc.all_exposures(ecosystem="heron", deployment_id="d2")[0]["advisory_id"] == \
        "A-heron"
    assert svc.all_exposures(T1, ecosystem="heron")[0]["deployment_id"] == "d1"
    assert len(svc.all_exposures(T2, ecosystem="heron")) == 1
    err(svc.exposures(ecosystem="pip"), 422, "validation_failed")


# ---- slots ----------------------------------------------------------------------------------

def released(svc):
    """{(eco, pkg): [versions]} gathered by the tests below."""
    return svc.__dict__.setdefault("_rel", {})


def rel(svc, eco, pkg, *versions):
    for v in versions:
        ok(svc.release(package=pkg, version=v, ecosystem=eco), 201)
        released(svc).setdefault((eco, pkg), []).append(v)


def slots_taken(upgrades):
    grouped = {(u["ecosystem"], u["package"], w2.order(u["ecosystem"], u["version"]))
               for u in upgrades if u["ecosystem"] != "plain"}
    return len(grouped) + sum(u["ecosystem"] == "plain" for u in upgrades)


def check(svc, plan, day, slots, yanked=(), frozen=()):
    """Rules 3 and 4 with stage 2's slot counting, yanks and freezes."""
    assert plan["day"] == day and plan["slots"] == slots
    ups = plan["upgrades"]
    deps = {d: ok(svc.get(f"/deployments/{d}", OPS))["deployment"] for d in ("d1", "d2", "d3")}

    def allowed_dep(d):
        return day % 7 in deps[d]["windows"] and d not in frozen

    def targets(eco, pkg):
        return [v for v in released(svc).get((eco, pkg), [])
                if not any(w2.same(eco, v, y) for (e, p, y) in yanked if (e, p) == (eco, pkg))]

    done = set()
    for u in ups:
        eco, pkg, d = u["ecosystem"], u["package"], u["deployment_id"]
        assert allowed_dep(d), u
        running = {(p["ecosystem"], p["package"]): p["version"] for p in deps[d]["packages"]}
        assert (eco, pkg) in running, u
        assert any(w2.same(eco, u["version"], v) for v in targets(eco, pkg)), u
        assert w2.order(eco, u["version"]) > w2.order(eco, running[(eco, pkg)]), u
        assert (d, eco, pkg) not in done, u
        done.add((d, eco, pkg))
    taken = slots_taken(ups)
    assert taken <= slots, (taken, ups)
    if taken < slots:
        for e in svc.all_exposures(limit=500):
            key = (e["deployment_id"], e["ecosystem"], e["package"])
            if key in done or not allowed_dep(e["deployment_id"]):
                continue
            ranges = ok(svc.get(f"/advisories/{e['advisory_id']}", OPS))["advisory"]["ranges"]
            closers = [v for v in targets(e["ecosystem"], e["package"])
                       if w2.order(e["ecosystem"], v) > w2.order(e["ecosystem"], e["version"])
                       and not w2.inside(e["ecosystem"], v, ranges)]
            assert not closers, f"rule 4: {taken}/{slots} slots, {e} closable by {closers}"
    return taken


def test_one_slot_for_many_deployments(svc):
    rel(svc, "crane", "libq", "1.0-1", "1.0-2")
    ok(adv(svc, eco="crane", package="libq", ranges=[{"introduced": None, "fixed": "1.0-2"}]),
       201)
    for d in ("d1", "d2", "d3"):
        ok(svc.scan(d, packages={"crane/libq": "1.0-1"}), 200)
    ok(svc.change("d2", day=0, windows=[0]), 200)
    p = ok(svc.plan(day=0, slots=2), 201)["plan"]
    assert sorted(u["deployment_id"] for u in p["upgrades"]) == ["d1", "d2", "d3"]
    check(svc, p, 0, 2)


def test_plain_upgrades_take_a_slot_each(svc):
    rel(svc, "plain", "libz", "1.0.0", "1.1.0")
    ok(adv(svc, ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(svc.scan("d1", packages={"libz": "1.0.0"}), 200)
    ok(svc.scan("d3", packages={"libz": "1.0.0"}), 200)
    p = ok(svc.plan(day=0, slots=1), 201)["plan"]
    assert len(p["upgrades"]) == 1
    check(svc, p, 0, 1)
    p = ok(svc.plan(day=7, slots=2), 201)["plan"]
    assert len(p["upgrades"]) == 2
    check(svc, p, 7, 2)


def test_same_version_written_differently_shares_a_slot(svc):
    rel(svc, "heron", "libz", "1.0", "2.0")
    ok(adv(svc, eco="heron", ranges=[{"introduced": None, "fixed": "2.0"}]), 201)
    ok(svc.scan("d1", packages={"heron/libz": "1.0"}), 200)
    ok(svc.scan("d3", packages={"heron/libz": "1.0.0"}), 200)
    p = ok(svc.plan(day=0, slots=1), 201)["plan"]
    check(svc, p, 0, 1)
    assert slots_taken(p["upgrades"]) == 1


def test_mixed_slot_counting_rules(svc):
    rel(svc, "wren", "libz", "1.0.0", "1.1.0", "1.2.0-rc.1", "1.2.0")
    rel(svc, "wren", "libq", "1.0.0", "1.1.0")
    rel(svc, "plain", "libp", "1.0.0", "1.1.0")
    rel(svc, "heron", "libh", "1.0", "1.1", "1.2")
    ok(adv(svc, "A1", eco="wren", ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(adv(svc, "A2", eco="wren", package="libq",
           ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(adv(svc, "A3", package="libp", ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(adv(svc, "A4", eco="heron", package="libh",
           ranges=[{"introduced": None, "fixed": "1.1"}]), 201)
    ok(adv(svc, "A5", eco="heron", package="libh",
           ranges=[{"introduced": "1.1", "fixed": "1.2"}]), 201)
    for d in ("d1", "d2", "d3"):
        ok(svc.scan(d, packages={"wren/libz": "1.0.0", "wren/libq": "1.0.0", "libp": "1.0.0",
                                 "heron/libh": "1.0" if d != "d3" else "1.1"}), 200)
    for day, slots in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 50), (7, 0)):
        p = ok(svc.plan(day=day, slots=slots), 201)["plan"]
        check(svc, p, day, slots)


# ---- yanks ----------------------------------------------------------------------------------

def test_yank_shape_and_errors(svc):
    rel(svc, "heron", "libz", "2.0")
    y = ok(svc.yank(version="2.0.0", ecosystem="heron", day=9), 200)
    assert y == {"yank": {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 9}}
    err(svc.yank(version="2.0", ecosystem="heron", day=9), 409, "already_yanked")
    err(svc.yank(version="3.0", ecosystem="heron", day=9), 409, "unknown_release")
    err(svc.yank(version="2.0.0", day=9), 409, "unknown_release")         # plain libz: none
    err(svc.yank(version="2.0", day=9), 422, "validation_failed")         # not a plain version
    err(svc.yank(version="2.0.0", ecosystem="wren", day=9), 409, "unknown_release")
    err(svc.yank(version="2.0", ecosystem="heron", day=8), 409, "stale_time")
    err(svc.post("/yanks", {"ecosystem": "heron", "package": "libz", "version": "2.0",
                            "day": 9, "x": 1}, FEED), 422, "validation_failed")
    err(svc.post("/yanks", {"ecosystem": "heron", "package": "libz", "day": 9}, FEED),
        422, "validation_failed")
    ok(svc.release(version="1.0.0", day=9), 201)
    assert ok(svc.yank(version="1.0.0", day=9), 200)["yank"]["ecosystem"] == "plain"


def test_yanked_release_still_scannable_but_never_planned(svc):
    rel(svc, "wren", "libz", "1.0.0", "1.1.0", "1.2.0")
    ok(adv(svc, eco="wren", ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(svc.yank(version="1.1.0+b", ecosystem="wren"), 200)
    ok(svc.scan("d1", packages={"wren/libz": "1.0.0"}), 200)
    ok(svc.scan("d2", packages={"wren/libz": "1.1.0"}), 200)          # yanked, still allowed
    p = ok(svc.plan(day=0, slots=2), 201)["plan"]
    assert [(u["deployment_id"], u["version"]) for u in p["upgrades"]] == [("d1", "1.2.0")]
    check(svc, p, 0, 2, yanked=[("wren", "libz", "1.1.0")])


def test_only_closer_yanked_means_no_upgrade(svc):
    rel(svc, "crane", "libz", "1.0-1", "1.0-2")
    ok(adv(svc, eco="crane", ranges=[{"introduced": None, "fixed": "1.0-2"}]), 201)
    ok(svc.scan("d3", packages={"crane/libz": "1.0-1"}), 200)
    ok(svc.yank(version="1.0-2", ecosystem="crane"), 200)
    p = ok(svc.plan(day=0, slots=3), 201)["plan"]
    assert p["upgrades"] == []


def test_yank_after_a_plan_applies_from_then_on(svc):
    rel(svc, "plain", "libz", "1.0.0", "1.1.0", "1.2.0")
    ok(adv(svc, ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(svc.scan("d3", packages={"libz": "1.0.0"}), 200)
    p = ok(svc.plan(day=0, slots=1), 201)["plan"]
    assert len(p["upgrades"]) == 1
    ok(svc.yank(version="1.1.0", day=1), 200)
    ok(svc.yank(version="1.2.0", day=1), 200)
    assert ok(svc.plan(day=1, slots=1), 201)["plan"]["upgrades"] == []


# ---- freezes --------------------------------------------------------------------------------

def test_freeze_shape_and_callers(svc):
    body = {"deployment_id": "d1", "from": 12, "until": 15, "day": 10}
    assert ok(svc.post("/freezes", body, T1), 201) == {"freeze": body}
    body = {"deployment_id": "d2", "from": 10, "until": 10, "day": 10}
    assert ok(svc.post("/freezes", body, OPS), 201) == {"freeze": body}
    err(svc.post("/freezes", {**body, "deployment_id": "d2"}, T1), 404, "not_found")
    err(svc.post("/freezes", {**body, "deployment_id": "nope"}, OPS), 404, "not_found")
    err(svc.post("/freezes", body, FEED), 403, "forbidden")
    err(svc.post("/freezes", body, SCANNER), 403, "forbidden")
    err(svc.post("/freezes", body, "nope"), 401, "unauthenticated")


@pytest.mark.parametrize("change", [
    {"from": 9}, {"until": 9}, {"from": 12, "until": 11}, {"from": -1}, {"from": "12"},
    {"until": 1.5}, {"from": True}, {"x": 1}, {"deployment_id": 5}, {"deployment_id": ""},
])
def test_bad_freeze_is_422(svc, change):
    body = {"deployment_id": "d1", "from": 10, "until": 12, "day": 10, **change}
    err(svc.post("/freezes", body, OPS), 422, "validation_failed")


@pytest.mark.parametrize("missing", ["deployment_id", "from", "until", "day"])
def test_freeze_missing_field_is_422(svc, missing):
    body = {"deployment_id": "d1", "from": 10, "until": 12, "day": 10}
    del body[missing]
    err(svc.post("/freezes", body, OPS), 422, "validation_failed")


def test_freeze_is_stale_checked_and_raises_day(svc):
    ok(svc.freeze("d1", 5, 6, day=5), 201)
    assert svc.summary()["day"] == 5
    err(svc.freeze("d1", 5, 6, day=4), 409, "stale_time")


def test_frozen_days_have_no_upgrades(svc):
    rel(svc, "plain", "libz", "1.0.0", "1.1.0")
    ok(adv(svc, ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(svc.scan("d3", packages={"libz": "1.0.0"}), 200)        # every day in windows
    ok(svc.freeze("d3", 1, 2, day=0, token=T1), 201)
    ok(svc.freeze("d3", 4, 4, day=0), 201)
    expect = {0: True, 1: False, 2: False, 3: True, 4: False, 5: True}
    for day, upgraded in expect.items():
        p = ok(svc.plan(day=day, slots=3), 201)["plan"]
        assert bool(p["upgrades"]) == upgraded, (day, p)
        check(svc, p, day, 3, frozen={"d3"} if not upgraded else ())


def test_freeze_today_applies_to_todays_plan(svc):
    rel(svc, "plain", "libz", "1.0.0", "1.1.0")
    ok(adv(svc, ranges=[{"introduced": None, "fixed": "1.1.0"}]), 201)
    ok(svc.scan("d3", packages={"libz": "1.0.0"}), 200)
    ok(svc.freeze("d3", 3, 3, day=3), 201)
    assert ok(svc.plan(day=3, slots=3), 201)["plan"]["upgrades"] == []


# ---- starting-policy-like choices that rule 3 constrains -----------------------------------------

def test_not_newer_by_order_is_never_planned(svc):
    rel(svc, "heron", "libz", "1.0", "2.0", "2.0.post1")
    ok(adv(svc, eco="heron", ranges=[{"introduced": None, "fixed": "2.0.post1"}]), 201)
    ok(svc.scan("d3", packages={"heron/libz": "2.0.0"}), 200)
    p = ok(svc.plan(day=0, slots=3), 201)["plan"]
    assert [w2.same("heron", u["version"], "2.0.post1") for u in p["upgrades"]] == [True]
    check(svc, p, 0, 3)
