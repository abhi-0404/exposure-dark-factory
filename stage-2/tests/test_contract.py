"""§2-§8: runtime contract, callers, validation, check order, releases, advisories, scans,
deployments, changes, tokens."""
import pytest

from conftest import FEED, OPS, SCANNER, T1, T2, err, fleet_body, ok


# ---- §4 health, reset -------------------------------------------------------------------

def test_health(api):
    assert api.get("/health").status_code == 200


def test_reset_returns_204_and_clears_state(libz):
    ok(libz.advise(), 201)
    ok(libz.scan(packages={"libz": "1.0.0"}), 200)
    assert libz.reset().status_code == 204
    err(libz.get("/advisories/A1", OPS), 404, "not_found")
    assert libz.get("/deployments/d1", OPS).json()["deployment"]["packages"] == []
    assert libz.all_exposures() == []
    s = libz.summary()
    assert (s["day"], s["open_exposures"], s["risk"]) == (0, 0, 0)
    ok(libz.release(version="1.0.0"), 201)       # releases cleared too


def test_reset_sets_day_back_to_zero(svc):
    ok(svc.release(version="1.0.0", day=50), 201)
    assert svc.reset().status_code == 204
    ok(svc.release(version="1.0.0", day=0), 201)


@pytest.mark.parametrize("mutate", [
    lambda b: b.update(extra=1),
    lambda b: b.pop("ops_token"),
    lambda b: b.update(feed_token=""),
    lambda b: b.update(feed_token=5),
    lambda b: b["teams"].append({"team_id": "t1", "token": "other"}),        # dup team id
    lambda b: b["teams"].append({"team_id": "t9", "token": "team1-tok"}),    # dup token
    lambda b: b.update(scanner_token="feed-tok"),                            # dup token
    lambda b: b["teams"][0].update(extra=1),
    lambda b: b["deployments"][0].update(criticality=0),
    lambda b: b["deployments"][0].update(criticality=6),
    lambda b: b["deployments"][0].update(criticality=True),
    lambda b: b["deployments"][0].update(criticality=2.5),
    lambda b: b["deployments"][0].update(windows=[]),
    lambda b: b["deployments"][0].update(windows=[1, 1]),
    lambda b: b["deployments"][0].update(windows=[7]),
    lambda b: b["deployments"][0].update(windows=[-1]),
    lambda b: b["deployments"][0].update(team_id="t9"),
    lambda b: b["deployments"][0].update(deployment_id="bad id"),
    lambda b: b["deployments"].append(dict(b["deployments"][0])),          # dup deployment
    lambda b: b["deployments"][0].update(extra=1),
    lambda b: b["teams"][0].update(team_id="x" * 65),
])
def test_invalid_reset_is_422_and_changes_nothing(svc, mutate):
    ok(svc.release(version="1.0.0"), 201)
    body = fleet_body()
    body["teams"] = [dict(t) for t in body["teams"]]
    body["deployments"] = [dict(d) for d in body["deployments"]]
    mutate(body)
    err(svc.reset(body), 422, "validation_failed")
    err(svc.release(version="1.0.0"), 409, "already_released")     # state kept
    assert svc.get("/deployments/d1", T1).status_code == 200


def test_reset_with_malformed_json_is_422(api):
    r = api.http.post("/_test/reset", content=b"{nope", headers={"Content-Type":
                                                                 "application/json"})
    err(r, 422, "validation_failed")


# ---- §5 callers ---------------------------------------------------------------------------

ENDPOINTS = {
    # name: (method, path, body, allowed tokens)
    "release": ("POST", "/releases", {"package": "libz", "version": "9.9.9", "day": 0}, {FEED}),
    "advise": ("POST", "/advisories", {"advisory_id": "AX", "package": "libz",
                                       "ranges": [{"introduced": None, "fixed": None}],
                                       "severity": 1, "likelihood": 1, "day": 0}, {FEED}),
    "flag": ("POST", "/advisories/A1/exploited", {"day": 0}, {FEED}),
    "scan": ("POST", "/deployments/d1/scans", {"day": 0, "packages": []}, {SCANNER}),
    "change": ("POST", "/deployments/d1/changes", {"day": 0, "criticality": 2}, {OPS}),
    "tokens": ("POST", "/tokens", {"team_id": "t2", "token": "fresh-new", "day": 0}, {OPS}),
    "plan": ("POST", "/plans", {"day": 0, "slots": 0}, {OPS}),
    "yank": ("POST", "/yanks", {"package": "libz", "version": "1.0.0", "day": 0}, {FEED}),
    "freeze": ("POST", "/freezes", {"deployment_id": "d1", "from": 0, "until": 0, "day": 0},
               {OPS, T1}),
    "deployment": ("GET", "/deployments/d1", None, {OPS, T1}),
    "advisory": ("GET", "/advisories/A1", None, {OPS}),
    "exposures": ("GET", "/exposures", None, {OPS, T1, T2}),
    "summary": ("GET", "/summary", None, {OPS}),
}


@pytest.fixture
def with_a1(libz):
    ok(libz.advise(), 201)
    return libz


@pytest.mark.parametrize("name", sorted(ENDPOINTS))
@pytest.mark.parametrize("token", [FEED, SCANNER, OPS, T1, T2])
def test_permission_matrix(with_a1, name, token):
    method, path, body, allowed = ENDPOINTS[name]
    if method == "GET":
        r = with_a1.get(path, token)
    else:
        r = with_a1.post(path, body, token)
    if token in allowed:
        assert r.status_code in (200, 201), r.text
    elif name in ("deployment", "freeze") and token == T2:
        err(r, 404, "not_found")             # another team's deployment is 404 to a team
    else:
        err(r, 403, "forbidden")


@pytest.mark.parametrize("name", sorted(ENDPOINTS))
@pytest.mark.parametrize("header", [None, "Bearer nope", "nope", "Bearer", "Basic ops-tok"])
def test_missing_or_unknown_token_is_401(with_a1, name, header):
    method, path, body, _ = ENDPOINTS[name]
    headers = {"Authorization": header} if header is not None else {}
    if method == "GET":
        r = with_a1.http.get(path, headers=headers)
    else:
        r = with_a1.post(path, body, headers=headers)
    err(r, 401, "unauthenticated")


def test_team_sees_own_deployment_only(svc):
    d = ok(svc.get("/deployments/d1", T1))["deployment"]
    assert d == {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3],
                 "packages": [], "last_scan_day": None} or \
        {k: d[k] for k in ("deployment_id", "team_id", "criticality", "windows", "packages",
                           "last_scan_day")} == {"deployment_id": "d1", "team_id": "t1",
                                                 "criticality": 3, "windows": [0, 3],
                                                 "packages": [], "last_scan_day": None}
    err(svc.get("/deployments/d2", T1), 404, "not_found")
    err(svc.get("/deployments/nope", T1), 404, "not_found")
    err(svc.get("/deployments/nope", OPS), 404, "not_found")


# ---- §4 check order ------------------------------------------------------------------------

def test_order_token_before_permission_and_path(svc):
    err(svc.post("/deployments/nope/changes", {"bad": 1}, "nope"), 401, "unauthenticated")


def test_order_permission_before_path_id(svc):
    err(svc.post("/deployments/nope/changes", {"day": 0, "criticality": 2}, SCANNER),
        403, "forbidden")
    err(svc.get("/advisories/nope", T1), 403, "forbidden")
    err(svc.post("/advisories/nope/exploited", {"day": 0}, OPS), 403, "forbidden")


def test_order_path_id_before_body(svc):
    err(svc.post("/deployments/nope/changes", {"junk": True}, OPS), 404, "not_found")
    err(svc.post("/deployments/nope/scans", {"junk": True}, SCANNER), 404, "not_found")
    err(svc.post("/advisories/nope/exploited", {"junk": True}, FEED), 404, "not_found")
    err(svc.post("/deployments/nope/scans", {"junk": True}, SCANNER, key=None), 404,
        "not_found")


def test_order_team_other_deployment_change_is_403_not_404(svc):
    err(svc.post("/deployments/d2/changes", {"day": 0, "criticality": 2}, T1), 403, "forbidden")


def test_order_body_before_stale(svc):
    ok(svc.release(version="1.0.0", day=5), 201)
    err(svc.post("/releases", {"package": "libz", "version": "01.0.0", "day": 1}, FEED),
        422, "validation_failed")


def test_order_stale_before_state(svc):
    ok(svc.release(version="1.0.0", day=5), 201)
    err(svc.release(version="1.0.0", day=4), 409, "stale_time")


def test_order_key_reuse_before_stale(svc):
    ok(svc.release(version="1.0.0", day=5, key="k1"), 201)
    err(svc.release(version="1.1.0", day=1, key="k1"), 409, "idempotency_key_reuse")


def test_order_body_before_missing_key_both_422(svc):
    err(svc.post("/releases", {"package": "libz"}, FEED, key=None), 422, "validation_failed")


def test_order_path_404_before_state_for_unknown_advisory_flag(svc):
    ok(svc.release(version="1.0.0", day=5), 201)
    err(svc.post("/advisories/nope/exploited", {"day": 1}, FEED), 404, "not_found")


# ---- §3 days ----------------------------------------------------------------------------

def test_stale_time_changes_nothing(svc):
    ok(svc.release(version="1.0.0", day=5), 201)
    err(svc.release(version="1.1.0", day=4), 409, "stale_time")
    ok(svc.release(version="1.1.0", day=5), 201)          # was not stored
    assert svc.summary()["day"] == 5


def test_same_day_is_not_stale(svc):
    ok(svc.release(version="1.0.0", day=3), 201)
    ok(svc.release(version="1.1.0", day=3), 201)


def test_refused_request_does_not_raise_day(svc):
    ok(svc.release(version="1.0.0", day=2), 201)
    err(svc.release(version="1.0.0", day=9), 409, "already_released")
    err(svc.scan("d1", day=9, packages={"libz": "7.7.7"}), 409, "unknown_release")
    ok(svc.release(version="1.1.0", day=3), 201)
    assert svc.summary()["day"] == 3


def test_every_mutating_kind_raises_day(libz):
    ok(libz.advise(day=1), 201)
    assert libz.summary()["day"] == 1
    ok(libz.flag(day=2), 200)
    assert libz.summary()["day"] == 2
    ok(libz.scan(day=3, packages={"libz": "1.0.0"}), 200)
    assert libz.summary()["day"] == 3
    ok(libz.change(day=4, criticality=2), 200)
    assert libz.summary()["day"] == 4
    ok(libz.post("/tokens", {"team_id": "t1", "token": "x-new", "day": 5}, OPS), 200)
    assert libz.summary()["day"] == 5
    ok(libz.plan(day=6, slots=0), 201)
    assert libz.summary()["day"] == 6
    err(libz.scan(day=5, packages={}), 409, "stale_time")


@pytest.mark.parametrize("day", [-1, 1.5, "3", None, True, [1]])
def test_bad_day_is_422(svc, day):
    err(svc.post("/releases", {"package": "libz", "version": "1.0.0", "day": day}, FEED),
        422, "validation_failed")


def test_missing_day_is_422(svc):
    err(svc.post("/releases", {"package": "libz", "version": "1.0.0"}, FEED),
        422, "validation_failed")


def test_large_day_accepted(svc):
    ok(svc.release(version="1.0.0", day=10 ** 12), 201)


# ---- §3 versions and names ------------------------------------------------------------------

@pytest.mark.parametrize("version", [
    "1.0", "1.0.0.0", "01.0.0", "1.00.0", "1.0.00", "1.0.0-rc1", "v1.0.0", " 1.0.0", "1.0.0 ",
    "1..0", "1.0.-1", "+1.0.0", "1.0.0\n", "1234567890.0.0", "0.0.1234567890", "", "a.b.c",
    "１.0.0", "1.0.0\u0000", 100, None, ["1.0.0"], "1.0.0+b1", "1!1.0.0", "0:1.0.0",
])
def test_bad_version_is_422(svc, version):
    err(svc.post("/releases", {"package": "libz", "version": version, "day": 0}, FEED),
        422, "validation_failed")


@pytest.mark.parametrize("version", ["0.0.0", "999999999.999999999.999999999", "10.20.30"])
def test_good_versions(svc, version):
    body = ok(svc.release(version=version), 201)
    assert body == {"release": {"ecosystem": "plain", "package": "libz", "version": version,
                                "day": 0}}


@pytest.mark.parametrize("package", ["Libz", "-libz", "lib_z", "lib.z", "", "a" * 65, "libz ",
                                     "lib/z", 5])
def test_bad_package_name_is_422(svc, package):
    err(svc.post("/releases", {"package": package, "version": "1.0.0", "day": 0}, FEED),
        422, "validation_failed")


@pytest.mark.parametrize("package", ["0", "a" * 64, "lib-z", "9lib", "a-"])
def test_good_package_names(svc, package):
    ok(svc.release(package=package), 201)


@pytest.mark.parametrize("advisory_id", ["", "a b", "a/b", "x" * 65, "é", 5, None])
def test_bad_advisory_id_is_422(svc, advisory_id):
    err(svc.advise(advisory_id=advisory_id), 422, "validation_failed")


@pytest.mark.parametrize("advisory_id", ["A", "x" * 64, "CVE-2024:1.2_3", "a.b-c"])
def test_good_advisory_ids(svc, advisory_id):
    ok(svc.advise(advisory_id=advisory_id), 201)
    ok(svc.get(f"/advisories/{advisory_id}", OPS))


# ---- §4 generic validation -------------------------------------------------------------------

def test_malformed_json_is_422(svc):
    err(svc.post("/releases", token=FEED, raw=b'{"package": "libz",'), 422, "validation_failed")


@pytest.mark.parametrize("raw", [b"[]", b'"x"', b"1", b"null", b""])
def test_non_object_body_is_422(svc, raw):
    err(svc.post("/releases", token=FEED, raw=raw), 422, "validation_failed")


def test_unknown_field_is_422(svc):
    err(svc.post("/releases", {"package": "libz", "version": "1.0.0", "day": 0, "x": 1}, FEED),
        422, "validation_failed")


def test_unknown_field_inside_object_is_422(libz):
    err(libz.advise(ranges=[{"introduced": "1.0.0", "fixed": "1.2.0", "x": 1}]),
        422, "validation_failed")
    err(libz.post("/deployments/d1/scans",
                  {"day": 0, "packages": [{"package": "libz", "version": "1.0.0", "x": 1}]},
                  SCANNER), 422, "validation_failed")


# ---- §6 releases ----------------------------------------------------------------------------

def test_release_shape_and_duplicate(svc):
    assert ok(svc.release(version="1.2.0", day=3), 201) == \
        {"release": {"ecosystem": "plain", "package": "libz", "version": "1.2.0", "day": 3}}
    err(svc.release(version="1.2.0", day=4), 409, "already_released")
    ok(svc.release(package="libq", version="1.2.0", day=4), 201)
    ok(svc.release(version="1.20.0", day=4), 201)


# ---- §7 advisories --------------------------------------------------------------------------

def test_advisory_shape_get_and_duplicate(svc):
    a = ok(svc.advise(ranges=[{"introduced": None, "fixed": "1.2.0"},
                              {"introduced": "2.0.0", "fixed": None}],
                      severity=75, likelihood=120, day=3), 201)
    want = {"advisory_id": "A1", "ecosystem": "plain", "package": "libz",
            "ranges": [{"introduced": None, "fixed": "1.2.0"},
                       {"introduced": "2.0.0", "fixed": None}],
            "severity": 75, "likelihood": 120, "published_day": 3, "exploited_day": None}
    assert a == {"advisory": want}
    assert ok(svc.get("/advisories/A1", OPS)) == {"advisory": want}
    err(svc.advise(day=3), 409, "already_exists")
    err(svc.get("/advisories/A2", OPS), 404, "not_found")


def test_advisory_needs_no_release(svc):
    ok(svc.advise(package="ghost"), 201)


@pytest.mark.parametrize("change", [
    {"ranges": []},
    {"ranges": [{"introduced": None, "fixed": None}] * 11},
    {"ranges": [{"introduced": "1.2.0", "fixed": "1.2.0"}]},
    {"ranges": [{"introduced": "1.3.0", "fixed": "1.2.0"}]},
    {"ranges": [{"introduced": "1.10.0", "fixed": "1.9.0"}]},
    {"ranges": [{"introduced": "1.0.0"}]},
    {"ranges": [{"fixed": "1.0.0"}]},
    {"ranges": [{"introduced": "1.0", "fixed": None}]},
    {"ranges": ["1.0.0"]},
    {"ranges": {"introduced": None, "fixed": None}},
    {"severity": 101}, {"severity": -1}, {"severity": 50.5}, {"severity": "50"},
    {"severity": True},
    {"likelihood": 1001}, {"likelihood": -1}, {"likelihood": None},
    {"package": "Bad"},
])
def test_bad_advisory_is_422(svc, change):
    body = {"advisory_id": "A1", "package": "libz",
            "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            "severity": 50, "likelihood": 100, "day": 0, **change}
    err(svc.post("/advisories", body, FEED), 422, "validation_failed")
    err(svc.get("/advisories/A1", OPS), 404, "not_found")


@pytest.mark.parametrize("change", [
    {"ranges": [{"introduced": None, "fixed": None}] * 10},
    {"severity": 0}, {"severity": 100}, {"likelihood": 0}, {"likelihood": 1000},
])
def test_boundary_advisories_accepted(svc, change):
    body = {"advisory_id": "A1", "package": "libz",
            "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            "severity": 50, "likelihood": 100, "day": 0, **change}
    ok(svc.post("/advisories", body, FEED), 201)


def test_exploited_flag(svc):
    ok(svc.advise(day=1), 201)
    a = ok(svc.flag(day=9))["advisory"]
    assert a["exploited_day"] == 9 and a["published_day"] == 1 and a["advisory_id"] == "A1"
    assert ok(svc.get("/advisories/A1", OPS))["advisory"]["exploited_day"] == 9
    err(svc.flag(day=10), 409, "already_exploited")
    err(svc.flag("nope", day=10), 404, "not_found")
    err(svc.post("/advisories/A1/exploited", {"day": 10, "x": 1}, FEED), 422,
        "validation_failed")


# ---- §8 scans, deployments, changes -------------------------------------------------------------

def test_scan_replaces_packages_in_package_order(libz):
    ok(libz.release(package="abc", version="2.0.0"), 201)
    d = ok(libz.post("/deployments/d1/scans", {"day": 4, "packages": [
        {"package": "libz", "version": "1.0.0"}, {"package": "abc", "version": "2.0.0"}]},
        SCANNER))["deployment"]
    assert d["packages"] == [{"ecosystem": "plain", "package": "abc", "version": "2.0.0"},
                             {"ecosystem": "plain", "package": "libz", "version": "1.0.0"}]
    assert d["last_scan_day"] == 4 and d["deployment_id"] == "d1"
    d = ok(libz.scan(day=5, packages={}))["deployment"]
    assert d["packages"] == [] and d["last_scan_day"] == 5
    assert ok(libz.get("/deployments/d1", T1))["deployment"]["packages"] == []


def test_scan_errors(libz):
    err(libz.post("/deployments/d1/scans", {"day": 0, "packages": [
        {"package": "libz", "version": "1.0.0"}, {"package": "libz", "version": "1.1.0"}]},
        SCANNER), 422, "validation_failed")
    err(libz.scan(packages={"libz": "3.0.0"}), 409, "unknown_release")
    err(libz.scan(packages={"other": "1.0.0"}), 409, "unknown_release")
    err(libz.post("/deployments/d1/scans", {"day": 0}, SCANNER), 422, "validation_failed")
    err(libz.post("/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz"}]},
                  SCANNER), 422, "validation_failed")
    err(libz.post("/deployments/d1/scans", {"day": 0, "packages": [
        {"package": "libz", "version": "1.0"}]}, SCANNER), 422, "validation_failed")
    err(libz.scan("nope"), 404, "not_found")
    d = ok(libz.get("/deployments/d1", OPS))["deployment"]
    assert d["packages"] == [] and d["last_scan_day"] is None


def test_scan_unknown_release_is_409_after_422_checks(libz):
    # body valid, state missing -> 409; mixed with a dup package -> 422 wins
    err(libz.post("/deployments/d1/scans", {"day": 0, "packages": [
        {"package": "nope", "version": "1.0.0"}, {"package": "nope", "version": "1.0.0"}]},
        SCANNER), 422, "validation_failed")


def test_change_updates_record(svc):
    d = ok(svc.change(day=2, criticality=5))["deployment"]
    assert (d["criticality"], d["windows"]) == (5, [0, 3])
    d = ok(svc.change(day=3, windows=[4, 1]))["deployment"]
    assert d["criticality"] == 5 and sorted(d["windows"]) == [1, 4]
    d = ok(svc.change(day=3, criticality=1, windows=[6]))["deployment"]
    assert (d["criticality"], d["windows"]) == (1, [6])
    got = ok(svc.get("/deployments/d1", T1))["deployment"]
    assert (got["criticality"], got["windows"]) == (1, [6])


@pytest.mark.parametrize("fields", [
    {}, {"criticality": 0}, {"criticality": 6}, {"criticality": None}, {"windows": []},
    {"windows": [1, 1]}, {"windows": [7]}, {"windows": None}, {"criticality": 2, "x": 1},
    {"team_id": "t2"},
])
def test_bad_change_is_422(svc, fields):
    err(svc.post("/deployments/d1/changes", {"day": 1, **fields}, OPS), 422, "validation_failed")
    d = ok(svc.get("/deployments/d1", OPS))["deployment"]
    assert (d["criticality"], d["windows"], d["team_id"]) == (3, [0, 3], "t1")


# ---- §5 tokens ------------------------------------------------------------------------------

def test_team_token_rotation(svc):
    r = ok(svc.post("/tokens", {"team_id": "t1", "token": "t1-new", "day": 12}, OPS))
    assert r == {"token": {"team_id": "t1", "day": 12}}
    assert "t1-new" not in str(r)
    err(svc.get("/deployments/d1", T1), 401, "unauthenticated")
    ok(svc.get("/deployments/d1", "t1-new"))
    err(svc.get("/deployments/d2", "t1-new"), 404, "not_found")


@pytest.mark.parametrize("role,old,path,body", [
    ("feed", FEED, "/releases", {"package": "libz", "version": "1.0.0", "day": 1}),
    ("scanner", SCANNER, "/deployments/d1/scans", {"day": 1, "packages": []}),
])
def test_role_token_rotation(svc, role, old, path, body):
    r = ok(svc.post("/tokens", {"role": role, "token": f"{role}-new", "day": 1}, OPS))
    assert r["token"]["day"] == 1 and f"{role}-new" not in str(r)
    err(svc.post(path, body, old), 401, "unauthenticated")
    assert svc.post(path, body, f"{role}-new").status_code in (200, 201)


@pytest.mark.parametrize("body,status,code", [
    ({"team_id": "t1", "role": "feed", "token": "n1", "day": 1}, 422, "validation_failed"),
    ({"token": "n1", "day": 1}, 422, "validation_failed"),
    ({"role": "ops", "token": "n1", "day": 1}, 422, "validation_failed"),
    ({"role": "team", "token": "n1", "day": 1}, 422, "validation_failed"),
    ({"role": "feed", "token": "", "day": 1}, 422, "validation_failed"),
    ({"role": "feed", "token": 5, "day": 1}, 422, "validation_failed"),
    ({"role": "feed", "day": 1}, 422, "validation_failed"),
    ({"role": "feed", "token": "n1"}, 422, "validation_failed"),
    ({"role": "feed", "token": "n1", "day": 1, "x": 1}, 422, "validation_failed"),
    ({"team_id": "t9", "token": "n1", "day": 1}, 404, "not_found"),
    ({"team_id": "t1", "token": FEED, "day": 1}, 409, "token_taken"),
    ({"role": "feed", "token": OPS, "day": 1}, 409, "token_taken"),
    ({"role": "scanner", "token": SCANNER, "day": 1}, 409, "token_taken"),
    ({"team_id": "t1", "token": T2, "day": 1}, 409, "token_taken"),
])
def test_token_errors(svc, body, status, code):
    err(svc.post("/tokens", body, OPS), status, code)
    ok(svc.get("/deployments/d1", T1))
    ok(svc.release(version="1.0.0", day=1), 201)


def test_token_once_held_is_taken(svc):
    ok(svc.post("/tokens", {"team_id": "t1", "token": "t1-b", "day": 1}, OPS))
    err(svc.post("/tokens", {"team_id": "t2", "token": T1, "day": 1}, OPS), 409, "token_taken")
    err(svc.post("/tokens", {"team_id": "t1", "token": T1, "day": 1}, OPS), 409, "token_taken")
    err(svc.post("/tokens", {"team_id": "t1", "token": "t1-b", "day": 1}, OPS), 409,
        "token_taken")
    ok(svc.post("/tokens", {"team_id": "t1", "token": "t1-c", "day": 1}, OPS))
    ok(svc.get("/deployments/d1", "t1-c"))
    err(svc.get("/deployments/d1", "t1-b"), 401, "unauthenticated")
