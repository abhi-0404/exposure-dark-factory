"""§2 durability: SIGKILL the container, start it again, every sent answer stays true.

Needs EXPOSURE_CONTAINER (the docker container name serving EXPOSURE_URL)."""
import os
import subprocess
import time

import httpx
import pytest

from conftest import OPS, T1, URL, err, ok

CONTAINER = os.environ.get("EXPOSURE_CONTAINER")
pytestmark = pytest.mark.skipif(not CONTAINER, reason="EXPOSURE_CONTAINER not set")


def hard_restart():
    subprocess.run(["docker", "kill", "--signal", "KILL", CONTAINER], check=True,
                   capture_output=True)
    subprocess.run(["docker", "start", CONTAINER], check=True, capture_output=True)
    started = time.monotonic()
    while time.monotonic() - started < 60:
        try:
            if httpx.get(f"{URL}/health", timeout=2).status_code == 200:
                return time.monotonic() - started
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    pytest.fail("no healthy answer 60 s after restart")


def state(c):
    return ([c.get(f"/deployments/{d}", OPS).json() for d in ("d1", "d2", "d3")],
            c.all_exposures(limit=500), c.summary(), c.get("/advisories/A1", OPS).json())


def test_kill_restart_keeps_everything(svc):
    for v in ("1.0.0", "1.1.0", "1.2.0"):
        ok(svc.release(version=v), 201)
    ok(svc.advise("A1", severity=95, day=1), 201)
    ok(svc.scan("d1", day=2, packages={"libz": "1.0.0"}, key="scan-1"), 200)
    ok(svc.scan("d3", day=2, packages={"libz": "1.1.0"}), 200)
    ok(svc.flag("A1", day=3), 200)
    ok(svc.change("d1", day=3, criticality=4), 200)
    ok(svc.post("/tokens", {"team_id": "t1", "token": "t1-r", "day": 3}, OPS))
    plan = ok(svc.plan(day=3, slots=2, key="plan-r"), 201)
    ok(svc.release(version="2.0.0", day=8), 201)
    before = state(svc)
    took = hard_restart()
    svc.http.close()
    svc.http = httpx.Client(base_url=URL, timeout=1.0)
    assert state(svc) == before
    assert ok(svc.plan(day=3, slots=2, key="plan-r"), 201) == plan
    err(svc.release(version="2.0.0", day=8), 409, "already_released")
    err(svc.release(version="2.0.1", day=7), 409, "stale_time")
    err(svc.get("/deployments/d1", T1), 401, "unauthenticated")
    ok(svc.get("/deployments/d1", "t1-r"))
    err(svc.plan(day=8, slots=0, key="plan-r"), 409, "idempotency_key_reuse")
    assert took < 60


def test_kill_right_after_answers(svc):
    """Many quick writes, then an immediate SIGKILL: every 201 must still be true."""
    done = []
    for i in range(40):
        r = svc.release(package=f"p{i}", version="1.0.0", day=i)
        assert r.status_code == 201
        done.append(i)
    hard_restart()
    svc.http.close()
    svc.http = httpx.Client(base_url=URL, timeout=1.0)
    for i in done:
        err(svc.release(package=f"p{i}", version="1.0.0", day=39), 409, "already_released")
    assert svc.summary()["day"] == 39
