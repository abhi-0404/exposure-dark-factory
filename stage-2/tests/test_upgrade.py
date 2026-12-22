"""Stage 2 "Upgrades": POST /_test/import accepts a stage-1 service's export.

Needs EXPOSURE_STAGE1_URL: a running build of the accepted stage-1 service."""
import os
import pathlib
import sys

import httpx
import pytest

from conftest import FEED, OPS, URL, err, ok

STAGE1 = os.environ.get("EXPOSURE_STAGE1_URL")
pytestmark = pytest.mark.skipif(not STAGE1, reason="EXPOSURE_STAGE1_URL not set")
sys.path.insert(0, str(pathlib.Path(os.environ.get(
    "EXPOSURE_WORLD_DIR", pathlib.Path(__file__).resolve().parents[5] /
    "starfield-buildathon-2026/challenges/exposure/test"))))
w1 = pytest.importorskip("world_1")


def stage1_doc(build):
    """Run `build(client)` against the stage-1 service and return its export."""
    from conftest import Client
    c = Client()
    c.http.close()
    c.http = httpx.Client(base_url=STAGE1, timeout=5)
    try:
        assert c.reset().status_code == 204
        extra = build(c)
        return c.http.get("/_test/export", timeout=10).json(), extra
    finally:
        c.close()


def small_history(c):
    for v in ("1.0.0", "1.1.0", "1.2.0"):
        ok(c.release(version=v, key=f"rel-{v}"), 201)
    ok(c.advise("A1", severity=95, day=1, key="adv-1"), 201)
    first_scan = ok(c.scan("d1", day=2, packages={"libz": "1.0.0"}, key="scan-1"))
    ok(c.scan("d3", day=2, packages={"libz": "1.1.0"}), 200)
    refused = c.release(version="1.0.0", day=2, key="dup-rel")
    err(refused, 409, "already_released")
    ok(c.flag("A1", day=3), 200)
    ok(c.post("/tokens", {"team_id": "t1", "token": "t1-up", "day": 3}, OPS))
    plan = ok(c.plan(day=3, slots=2, key="plan-3"), 201)
    return {"scan": first_scan, "refused": refused.json(), "plan": plan,
            "summary": c.summary(), "exposures": c.all_exposures(limit=500)}


def test_stage1_export_imports_and_continues(svc):
    doc, s1 = stage1_doc(small_history)
    r = svc.http.post("/_test/import", json=doc, timeout=10)
    assert r.status_code == 204, r.text
    # same account, every package now plain
    assert svc.summary() == s1["summary"] or \
        {k: svc.summary()[k] for k in s1["summary"]} == s1["summary"]
    got = svc.all_exposures(limit=500)
    assert [{k: e[k] for k in s1["exposures"][0]} for e in got] == s1["exposures"]
    assert {e["ecosystem"] for e in got} == {"plain"}
    d = ok(svc.get("/deployments/d1", OPS))["deployment"]
    assert d["packages"] == [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}]
    assert ok(svc.get("/advisories/A1", OPS))["advisory"]["ecosystem"] == "plain"
    # completed responses repeat exactly as the stage-1 service gave them
    assert ok(svc.scan("d1", day=2, packages={"libz": "1.0.0"}, key="scan-1")) == s1["scan"]
    again = svc.release(version="1.0.0", day=2, key="dup-rel")
    assert (again.status_code, again.json()) == (409, s1["refused"])
    assert ok(svc.plan(day=3, slots=2, key="plan-3"), 201) == s1["plan"]
    assert ok(svc.release(version="1.0.0", key="rel-1.0.0"), 201) == \
        {"release": {"package": "libz", "version": "1.0.0", "day": 0}}
    # the quarter continues: day, tokens, plans, releases carried over
    err(svc.release(version="5.0.0", day=2), 409, "stale_time")
    err(svc.plan(day=3, slots=1), 409, "already_planned")
    err(svc.get("/deployments/d1", "team1-tok"), 401, "unauthenticated")
    ok(svc.get("/deployments/d1", "t1-up"))
    err(svc.release(version="1.2.0", day=3), 409, "already_released")
    err(svc.release(version="1.2.0", ecosystem="plain", day=3), 409, "already_released")
    ok(svc.release(version="1.2.0", ecosystem="wren", day=3), 201)
    ok(svc.yank(version="1.2.0", day=4), 200)
    ok(svc.freeze("d1", 4, 5, day=4), 201)
    ok(svc.plan(day=4, slots=3), 201)
    # and the stage-2 service's own export round-trips the merged history
    before = (svc.summary(), svc.all_exposures(limit=500))
    doc2 = svc.get("/_test/export", timeout=10).json()
    assert svc.reset().status_code == 204
    assert svc.http.post("/_test/import", json=doc2, timeout=10).status_code == 204
    assert (svc.summary(), svc.all_exposures(limit=500)) == before
    assert ok(svc.plan(day=3, slots=2, key="plan-3"), 201) == s1["plan"]


def test_foreign_docs_still_422(svc):
    doc, _ = stage1_doc(small_history)
    ok(svc.release(version="7.7.7"), 201)
    for bad in ({**doc, "format": "something-else"}, {"format": doc.get("format")},
                {"entries": doc.get("entries")}, [doc], {**doc, "extra": 1}):
        err(svc.http.post("/_test/import", json=bad, timeout=10), 422, "validation_failed")
    err(svc.release(version="7.7.7"), 409, "already_released")       # unchanged


@pytest.mark.parametrize("seed,stop", [(5, 12), (6, 25)])
def test_stage1_quarter_continues_after_upgrade(seed, stop):
    """As the harness does: play `stop` days on stage 1 under world_1, move the export into
    this service, then finish the quarter here and audit it."""
    quarter = w1.make_quarter(seed, deployments=60, teams=4, packages=25, advisories=90,
                              days=35)
    previous, service = w1.Http(STAGE1), w1.Http(URL)
    try:
        played = w1.World(quarter, previous, 1)
        for _ in range(stop):
            played.step()
        document = previous.client.get("/_test/export", timeout=10).json()
        r = service.client.post("/_test/import", json=document, timeout=10)
        assert r.status_code == 204, r.text
        played.service = service
        played.replay_last()              # the last stage-1 answer repeats exactly
        played.play()
        w1.audit(played)
    finally:
        previous.close()
        service.close()
