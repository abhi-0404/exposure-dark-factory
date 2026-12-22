"""§12 retries, §13 state transfer, §2 concurrency and response time."""
import concurrent.futures as cf
import time

import httpx
import pytest

from conftest import FEED, OPS, SCANNER, T1, URL, Client, err, ok


# ---- §12 keys -------------------------------------------------------------------------------

MUTATIONS = {
    "release": ("/releases", {"package": "libz", "version": "3.0.0", "day": 1}, FEED),
    "advise": ("/advisories", {"advisory_id": "AK", "package": "libz",
                               "ranges": [{"introduced": None, "fixed": None}],
                               "severity": 1, "likelihood": 1, "day": 1}, FEED),
    "flag": ("/advisories/A1/exploited", {"day": 1}, FEED),
    "scan": ("/deployments/d1/scans", {"day": 1, "packages": []}, SCANNER),
    "change": ("/deployments/d1/changes", {"day": 1, "criticality": 2}, OPS),
    "tokens": ("/tokens", {"team_id": "t2", "token": "k-new", "day": 1}, OPS),
    "plan": ("/plans", {"day": 1, "slots": 0}, OPS),
    "yank": ("/yanks", {"package": "libz", "version": "1.1.0", "day": 1}, FEED),
    "freeze": ("/freezes", {"deployment_id": "d1", "from": 1, "until": 2, "day": 1}, OPS),
}


@pytest.fixture
def with_a1(libz):
    ok(libz.advise(), 201)
    return libz


@pytest.mark.parametrize("name", sorted(MUTATIONS))
@pytest.mark.parametrize("key", [None, "", "x" * 201])
def test_missing_or_bad_key_is_422(with_a1, name, key):
    path, body, token = MUTATIONS[name]
    err(with_a1.post(path, body, token, key=key), 422, "validation_failed")


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_key_of_200_chars_ok_and_replay_identical(with_a1, name):
    path, body, token = MUTATIONS[name]
    key = "k" * 200
    first = with_a1.post(path, body, token, key=key)
    assert first.status_code in (200, 201), first.text
    again = with_a1.post(path, body, token, key=key)
    assert (again.status_code, again.json()) == (first.status_code, first.json())


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_same_key_different_body_is_reuse(with_a1, name):
    path, body, token = MUTATIONS[name]
    first = with_a1.post(path, body, token, key="K")
    assert first.status_code in (200, 201), first.text
    changed = {**body, "until": 3} if name == "freeze" else {**body, "day": 2}
    err(with_a1.post(path, changed, token, key="K"), 409, "idempotency_key_reuse")


def test_same_key_other_path_is_reuse(with_a1):
    ok(with_a1.release(version="3.0.0", key="K"), 201)
    err(with_a1.flag(key="K"), 409, "idempotency_key_reuse")
    ok(with_a1.flag(), 200)


def test_keys_are_scoped_to_the_caller(with_a1):
    ok(with_a1.release(version="3.0.0", key="shared"), 201)
    ok(with_a1.scan(packages={}, key="shared"), 200)
    ok(with_a1.plan(day=0, slots=0, key="shared"), 201)


def test_replay_changes_nothing(with_a1):
    ok(with_a1.scan(packages={"libz": "1.0.0"}), 200)
    first = ok(with_a1.plan(day=0, slots=5, key="P"), 201)
    assert ok(with_a1.plan(day=0, slots=5, key="P"), 201) == first   # not already_planned
    ok(with_a1.release(version="3.0.0", key="R"), 201)
    ok(with_a1.release(version="3.0.0", key="R"), 201)               # not already_released
    ok(with_a1.advise("A9", key="A"), 201)
    ok(with_a1.advise("A9", key="A"), 201)
    ok(with_a1.flag(key="F"), 200)
    ok(with_a1.flag(key="F"), 200)


def test_refusal_is_replayed(with_a1):
    first = with_a1.release(version="1.0.0", key="dup")
    err(first, 409, "already_released")
    again = with_a1.release(version="1.0.0", key="dup")
    assert (again.status_code, again.json()) == (409, first.json())


def test_refusal_replayed_even_when_state_changed(svc):
    """First answer 409 unknown_release; after the release exists, the retry still says 409."""
    first = svc.scan(packages={"libz": "1.0.0"}, key="S")
    err(first, 409, "unknown_release")
    ok(svc.release(version="1.0.0"), 201)
    again = svc.scan(packages={"libz": "1.0.0"}, key="S")
    assert (again.status_code, again.json()) == (409, first.json())
    assert ok(svc.get("/deployments/d1", OPS))["deployment"]["last_scan_day"] is None


def test_stale_refusal_is_replayed(svc):
    ok(svc.release(version="1.0.0", day=5), 201)
    first = svc.release(version="1.1.0", day=3, key="old")
    err(first, 409, "stale_time")
    again = svc.release(version="1.1.0", day=3, key="old")
    assert (again.status_code, again.json()) == (409, first.json())


def test_replay_recognised_before_stale_time(svc):
    first = ok(svc.release(version="1.0.0", day=0, key="early"), 201)
    ok(svc.release(version="1.1.0", day=9), 201)
    assert ok(svc.release(version="1.0.0", day=0, key="early"), 201) == first


def test_keys_survive_token_rotation(svc):
    first = ok(svc.release(version="1.0.0", key="rot"), 201)
    ok(svc.post("/tokens", {"role": "feed", "token": "feed-2", "day": 0}, OPS))
    again = svc.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0}, "feed-2",
                     key="rot")
    assert (again.status_code, again.json()) == (201, first)


def test_key_reuse_check_after_body_validation(svc):
    ok(svc.release(version="1.0.0", key="v"), 201)
    err(svc.post("/releases", {"package": "libz", "version": "bad", "day": 0}, FEED, key="v"),
        422, "validation_failed")


def test_simultaneous_same_key_one_effect(svc):
    ok(svc.release(version="1.0.0"), 201)
    ok(svc.advise(), 201)

    def go(_):
        c = Client()
        try:
            r = c.flag(day=1, key="same-flag")
            return r.status_code, r.json()
        finally:
            c.close()

    with cf.ThreadPoolExecutor(20) as pool:
        answers = list(pool.map(go, range(20)))
    assert len(set(str(a) for a in answers)) == 1, answers
    assert answers[0][0] == 200


def test_simultaneous_duplicates_exactly_one_wins(svc):
    def go(i):
        c = Client()
        try:
            return c.release(version="4.0.0", day=1).status_code
        finally:
            c.close()

    with cf.ThreadPoolExecutor(25) as pool:
        codes = list(pool.map(go, range(25)))
    assert codes.count(201) == 1 and codes.count(409) == 24, codes


def test_simultaneous_plans_one_per_day(libz):
    ok(libz.advise(), 201)
    ok(libz.scan("d3", packages={"libz": "1.0.0"}), 200)

    def go(i):
        c = Client()
        try:
            return c.plan(day=2, slots=3).status_code
        finally:
            c.close()

    with cf.ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(go, range(20)))
    assert codes.count(201) == 1 and codes.count(409) == 19, codes


# ---- §2 concurrency and time ---------------------------------------------------------------

def test_fifty_in_flight_within_a_second(libz):
    ok(libz.advise(), 201)
    for d in ("d1", "d2", "d3"):
        ok(libz.scan(d, packages={"libz": "1.0.0"}), 200)

    def go(i):
        c = Client()
        try:
            started = time.monotonic()
            if i % 5 == 0:
                r = c.release(package=f"p{i}", version="1.0.0", day=1)
                want = 201
            elif i % 5 == 1:
                r = c.get("/summary", OPS)
                want = 200
            elif i % 5 == 2:
                r = c.get("/deployments/d1", T1)
                want = 200
            elif i % 5 == 3:
                r = c.scan(["d1", "d2", "d3"][i % 3], day=1, packages={"libz": "1.0.0"})
                want = 200
            else:
                r = c.exposures()
                want = 200
            return r.status_code == want, time.monotonic() - started, r.text
        finally:
            c.close()

    with cf.ThreadPoolExecutor(50) as pool:
        out = list(pool.map(go, range(50)))
    assert all(o[0] for o in out), [o for o in out if not o[0]][:3]
    assert max(o[1] for o in out) < 1.0, max(o[1] for o in out)
    assert len(libz.all_exposures()) == 3


# ---- §13 export/import ------------------------------------------------------------------------

def snapshot(c):
    return {
        "deps": [c.get(f"/deployments/{d}", OPS).json() for d in ("d1", "d2", "d3")],
        "exp": c.all_exposures(limit=500),
        "sum": c.summary(),
        "adv": [c.get(f"/advisories/{a}", OPS).json() for a in ("A1", "A2")],
    }


def build_state(c):
    for v in ("1.0.0", "1.1.0", "1.2.0"):
        ok(c.release(version=v), 201)
    ok(c.advise("A1", severity=95, day=1), 201)
    ok(c.advise("A2", ranges=[{"introduced": None, "fixed": None}], day=1), 201)
    ok(c.scan("d1", day=2, packages={"libz": "1.0.0"}), 200)
    ok(c.scan("d3", day=2, packages={"libz": "1.1.0"}), 200)
    ok(c.flag("A1", day=3), 200)
    ok(c.change("d1", day=3, criticality=5, windows=[3, 4]), 200)
    ok(c.post("/tokens", {"team_id": "t1", "token": "t1-new", "day": 3}, OPS))
    ok(c.post("/tokens", {"role": "scanner", "token": "scan-new", "day": 3}, OPS))
    plan = c.plan(day=4, slots=2, key="plan-key")
    ok(plan, 201)
    ok(c.release(version="9.0.0", day=20, key="late"), 201)
    return plan.json()


def test_export_import_round_trip(svc):
    plan = build_state(svc)
    before = snapshot(svc)
    doc = svc.get("/_test/export", timeout=10)
    assert doc.status_code == 200
    document = doc.json()
    assert svc.reset().status_code == 204
    assert svc.all_exposures() == []
    r = svc.http.post("/_test/import", json=document, timeout=10)
    assert r.status_code == 204, r.text
    assert snapshot(svc) == before
    # completed responses, highest day, tokens, plans all carried over
    assert ok(svc.plan(day=4, slots=2, key="plan-key"), 201) == plan
    err(svc.plan(day=4, slots=1), 409, "stale_time")
    err(svc.release(version="9.0.1", day=20, key="late"), 409, "idempotency_key_reuse")
    err(svc.plan(day=20, slots=1, key="plan-key"), 409, "idempotency_key_reuse")
    err(svc.get("/deployments/d1", T1), 401, "unauthenticated")
    ok(svc.get("/deployments/d1", "t1-new"))
    err(svc.scan("d1", day=20, packages={}), 401, "unauthenticated")
    ok(svc.post("/deployments/d1/scans", {"day": 20, "packages": []}, "scan-new"))
    err(svc.post("/tokens", {"team_id": "t2", "token": T1, "day": 20}, OPS), 409, "token_taken")
    err(svc.release(version="1.2.0", day=20), 409, "already_released")
    ok(svc.plan(day=21, slots=1), 201)
    err(svc.plan(day=21, slots=1), 409, "already_planned")


def test_export_is_repeatable_and_import_twice(svc):
    build_state(svc)
    a = svc.get("/_test/export", timeout=10).json()
    assert svc.http.post("/_test/import", json=a, timeout=10).status_code == 204
    assert svc.http.post("/_test/import", json=a, timeout=10).status_code == 204
    b = svc.get("/_test/export", timeout=10).json()
    assert svc.http.post("/_test/import", json=b, timeout=10).status_code == 204


@pytest.mark.parametrize("doc", [{}, [], "x", 1, None, {"teams": []}, {"version": 999}])
def test_import_of_foreign_document_is_422_and_changes_nothing(svc, doc):
    build_state(svc)
    before = snapshot(svc)
    r = svc.http.post("/_test/import", json=doc, timeout=10)
    err(r, 422, "validation_failed")
    assert snapshot(svc) == before


def test_import_of_malformed_json_is_422(svc):
    r = svc.http.post("/_test/import", content=b"{oops",
                      headers={"Content-Type": "application/json"}, timeout=10)
    err(r, 422, "validation_failed")


def test_import_of_truncated_export_is_422(svc):
    build_state(svc)
    before = snapshot(svc)
    doc = svc.get("/_test/export", timeout=10).json()
    if isinstance(doc, dict):
        broken = {k: v for i, (k, v) in enumerate(doc.items()) if i != 0}
        r = svc.http.post("/_test/import", json=broken, timeout=10)
        err(r, 422, "validation_failed")
        assert snapshot(svc) == before


def test_health_and_test_endpoints_need_no_token():
    with httpx.Client(base_url=URL, timeout=10) as h:
        assert h.get("/health").status_code == 200
        assert h.get("/_test/export").status_code == 200
