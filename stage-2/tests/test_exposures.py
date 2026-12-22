"""§1 rules 2 and 5, §9 exposures, §11 summary."""
import pytest

from conftest import OPS, T1, T2, err, ok


def one(svc, token=OPS, **params):
    rows = svc.all_exposures(token, **params)
    assert len(rows) == 1, rows
    return rows[0]


def test_scan_opens_exposure_with_all_fields(libz):
    ok(libz.advise(severity=75, day=0), 201)
    ok(libz.scan(day=4, packages={"libz": "1.0.0"}), 200)
    e = one(libz)
    assert {k: e[k] for k in ("deployment_id", "advisory_id", "package", "version",
                              "opened_day", "fix_by", "exploited", "overdue")} == \
        {"deployment_id": "d1", "advisory_id": "A1", "package": "libz", "version": "1.0.0",
         "opened_day": 4, "fix_by": 34, "exploited": False, "overdue": False}
    body = ok(libz.exposures())
    assert body["has_more"] is False


def test_publication_opens_exposure_on_its_day(libz):
    ok(libz.scan(day=1, packages={"libz": "1.1.0"}), 200)
    assert libz.all_exposures() == []
    ok(libz.advise(severity=95, day=6), 201)
    e = one(libz)
    assert (e["opened_day"], e["fix_by"], e["version"]) == (6, 13, "1.1.0")


@pytest.mark.parametrize("severity,days", [
    (100, 7), (90, 7), (89, 30), (70, 30), (69, 90), (40, 90), (39, 180), (0, 180)])
def test_fix_by_bands(libz, severity, days):
    ok(libz.advise(severity=severity, day=2), 201)
    ok(libz.scan(day=3, packages={"libz": "1.0.0"}), 200)
    assert one(libz)["fix_by"] == 3 + days


@pytest.mark.parametrize("ranges,version,inside", [
    ([{"introduced": "1.0.0", "fixed": "1.2.0"}], "1.0.0", True),      # introduced inclusive
    ([{"introduced": "1.0.0", "fixed": "1.2.0"}], "1.1.0", True),
    ([{"introduced": "1.0.0", "fixed": "1.2.0"}], "1.2.0", False),     # fixed exclusive
    ([{"introduced": "1.1.0", "fixed": "1.2.0"}], "1.0.0", False),
    ([{"introduced": "1.0.0", "fixed": "1.2.0"}], "1.10.0", False),    # numeric compare
    ([{"introduced": "1.2.0", "fixed": "1.11.0"}], "1.10.0", True),
    ([{"introduced": None, "fixed": "1.1.0"}], "1.0.0", True),
    ([{"introduced": None, "fixed": "1.1.0"}], "1.1.0", False),
    ([{"introduced": "1.2.0", "fixed": None}], "1.10.0", True),
    ([{"introduced": "1.2.0", "fixed": None}], "1.1.0", False),
    ([{"introduced": None, "fixed": None}], "1.0.0", True),
    ([{"introduced": "1.0.0", "fixed": "1.1.0"},
      {"introduced": "1.2.0", "fixed": None}], "1.10.0", True),
    ([{"introduced": "1.0.0", "fixed": "1.1.0"},
      {"introduced": "1.2.0", "fixed": None}], "1.1.0", False),
])
def test_range_membership(libz, ranges, version, inside):
    ok(libz.advise(ranges=ranges), 201)
    ok(libz.scan(packages={"libz": version}), 200)
    assert len(libz.all_exposures()) == (1 if inside else 0)


def test_other_package_does_not_expose(libz):
    ok(libz.release(package="libq", version="1.0.0"), 201)
    ok(libz.advise(package="libq"), 201)
    ok(libz.scan(packages={"libz": "1.0.0"}), 200)
    assert libz.all_exposures() == []


def test_version_change_inside_range_keeps_exposure(libz):
    ok(libz.advise(severity=50), 201)
    ok(libz.scan(day=1, packages={"libz": "1.0.0"}), 200)
    ok(libz.scan(day=5, packages={"libz": "1.1.0"}), 200)
    e = one(libz)
    assert (e["opened_day"], e["fix_by"], e["version"]) == (1, 91, "1.1.0")


def test_close_and_reopen_is_a_new_exposure(libz):
    ok(libz.advise(severity=95), 201)
    ok(libz.scan(day=1, packages={"libz": "1.0.0"}), 200)
    ok(libz.scan(day=3, packages={"libz": "1.2.0"}), 200)
    assert libz.all_exposures() == []
    ok(libz.scan(day=20, packages={"libz": "1.1.0"}), 200)
    e = one(libz)
    assert (e["opened_day"], e["fix_by"], e["overdue"]) == (20, 27, False)


def test_empty_scan_closes_and_removing_package_closes(libz):
    ok(libz.release(package="libq", version="1.0.0"), 201)
    ok(libz.advise(), 201)
    ok(libz.advise("A2", package="libq", ranges=[{"introduced": None, "fixed": None}]), 201)
    ok(libz.scan(day=1, packages={"libz": "1.0.0", "libq": "1.0.0"}), 200)
    assert len(libz.all_exposures()) == 2
    ok(libz.scan(day=2, packages={"libq": "1.0.0"}), 200)
    assert [e["advisory_id"] for e in libz.all_exposures()] == ["A2"]
    ok(libz.scan(day=3, packages={}), 200)
    assert libz.all_exposures() == []


def test_exploited_and_overdue_flags(libz):
    ok(libz.advise(severity=95, day=0), 201)            # fix_by = opened + 7
    ok(libz.scan(day=1, packages={"libz": "1.0.0"}), 200)
    assert one(libz)["exploited"] is False
    ok(libz.flag(day=2), 200)
    assert one(libz)["exploited"] is True
    ok(libz.release(version="5.0.0", day=8), 201)        # highest day 8 == fix_by
    assert one(libz)["overdue"] is False
    ok(libz.release(version="5.0.1", day=9), 201)
    assert one(libz)["overdue"] is True


def test_fix_by_does_not_move_on_change_or_later_scans(libz):
    ok(libz.advise(severity=75), 201)
    ok(libz.scan(day=1, packages={"libz": "1.0.0"}), 200)
    ok(libz.change(day=2, criticality=5, windows=[2]), 200)
    ok(libz.scan(day=3, packages={"libz": "1.1.0"}), 200)
    ok(libz.flag(day=4), 200)
    assert one(libz)["fix_by"] == 31


def test_scan_of_same_packages_does_not_reopen(libz):
    ok(libz.advise(), 201)
    ok(libz.scan(day=1, packages={"libz": "1.0.0"}), 200)
    ok(libz.scan(day=4, packages={"libz": "1.0.0"}), 200)
    assert one(libz)["opened_day"] == 1


def test_exposure_opened_before_publication_is_impossible(libz):
    """Advisory published day 5; a deployment scanned running the version on day 1 opens on 5."""
    ok(libz.scan(day=1, packages={"libz": "1.0.0"}), 200)
    ok(libz.advise(day=5), 201)
    assert one(libz)["opened_day"] == 5


# ---- listing ------------------------------------------------------------------------------

@pytest.fixture
def many(libz):
    """d1, d2, d3 all run libz 1.0.0; advisories A1, A10, A2, B exposed."""
    for aid in ("A2", "A10", "B", "A1"):
        ok(libz.advise(aid), 201)
    for d in ("d1", "d2", "d3"):
        ok(libz.scan(d, packages={"libz": "1.0.0"}), 200)
    return libz


ORDER = [(d, a) for d in ("d1", "d2", "d3") for a in ("A1", "A10", "A2", "B")]


def test_order_is_deployment_then_advisory_as_strings(many):
    rows = many.all_exposures()
    assert [(r["deployment_id"], r["advisory_id"]) for r in rows] == ORDER


def test_pagination(many):
    seen, after = [], None
    while True:
        params = {"limit": 5}
        if after:
            params["after"] = after
        body = ok(many.exposures(**params))
        assert len(body["exposures"]) <= 5
        seen += [(r["deployment_id"], r["advisory_id"]) for r in body["exposures"]]
        if not body["has_more"]:
            break
        last = body["exposures"][-1]
        after = f"{last['deployment_id']}/{last['advisory_id']}"
    assert seen == ORDER


def test_exact_page_has_more_false(many):
    body = ok(many.exposures(limit=12))
    assert len(body["exposures"]) == 12 and body["has_more"] is False
    body = ok(many.exposures(limit=11))
    assert len(body["exposures"]) == 11 and body["has_more"] is True


def test_default_limit_is_100(svc):
    body = {"teams": [{"team_id": "t1", "token": "tt"}],
            "deployments": [{"deployment_id": f"d{i:03}", "team_id": "t1", "criticality": 1,
                             "windows": [0]} for i in range(60)],
            "feed_token": "feed-tok", "scanner_token": "scanner-tok", "ops_token": "ops-tok"}
    assert svc.reset(body).status_code == 204
    ok(svc.release(version="1.0.0"), 201)
    ok(svc.advise("A1"), 201)
    ok(svc.advise("A2"), 201)
    for i in range(60):
        ok(svc.scan(f"d{i:03}", packages={"libz": "1.0.0"}), 200)
    page = ok(svc.exposures())
    assert len(page["exposures"]) == 100 and page["has_more"] is True
    page = ok(svc.exposures(limit=500))
    assert len(page["exposures"]) == 120 and page["has_more"] is False


def test_after_an_absent_key_continues_after_it(many):
    rows = many.all_exposures(after="d1/A3")          # "A2" < "A3" < "B"
    assert [(r["deployment_id"], r["advisory_id"]) for r in rows] == ORDER[3:]
    rows = many.all_exposures(after="d2/B")
    assert [(r["deployment_id"], r["advisory_id"]) for r in rows] == ORDER[8:]
    assert many.all_exposures(after="zz/zz") == []
    rows = many.all_exposures(after="d1/A1")
    assert [(r["deployment_id"], r["advisory_id"]) for r in rows] == ORDER[1:]


def test_filter_by_deployment(many):
    rows = many.all_exposures(deployment_id="d2")
    assert [(r["deployment_id"], r["advisory_id"]) for r in rows] == ORDER[4:8]
    rows = many.all_exposures(deployment_id="d2", after="d2/A10", limit=1)
    assert [(r["deployment_id"], r["advisory_id"]) for r in rows] == [("d2", "A2")]
    err(many.exposures(deployment_id="nope"), 404, "not_found")


def test_team_sees_own_exposures(many):
    rows = many.all_exposures(T1)
    assert {r["deployment_id"] for r in rows} == {"d1", "d3"} and len(rows) == 8
    rows = many.all_exposures(T2)
    assert {r["deployment_id"] for r in rows} == {"d2"}
    err(many.exposures(T1, deployment_id="d2"), 404, "not_found")
    err(many.exposures(T2, deployment_id="d1"), 404, "not_found")
    assert len(many.all_exposures(T1, deployment_id="d3")) == 4


@pytest.mark.parametrize("params", [
    {"limit": 0}, {"limit": 501}, {"limit": -1}, {"limit": "x"}, {"limit": "1.5"},
    {"limit": ""}, {"after": "d1"}, {"after": "d1/A1/x"}, {"after": "/A1"}, {"after": "d1/"},
    {"after": "d 1/A1"}, {"after": ""},
])
def test_bad_list_params_are_422(many, params):
    err(many.exposures(**params), 422, "validation_failed")


@pytest.mark.parametrize("limit", [1, 500])
def test_limit_bounds_ok(many, limit):
    assert len(ok(many.exposures(limit=limit))["exposures"]) == min(limit, 12)


# ---- summary ----------------------------------------------------------------------------

def test_summary_counts_and_risk(libz):
    ok(libz.release(package="libq", version="1.0.0"), 201)
    ok(libz.advise("A1", severity=95, day=0), 201)                    # fix_by +7
    ok(libz.advise("A2", package="libq", severity=60,
                   ranges=[{"introduced": None, "fixed": None}], day=0), 201)   # +90
    ok(libz.scan("d1", day=1, packages={"libz": "1.0.0", "libq": "1.0.0"}), 200)   # crit 3
    ok(libz.scan("d2", day=1, packages={"libz": "1.1.0"}), 200)                    # crit 5
    s = libz.summary()
    assert s == {"day": 1, "open_exposures": 3, "overdue": 0, "exploited_open": 0,
                 "risk": 3 * 95 + 3 * 60 + 5 * 95} or \
        {k: s[k] for k in ("day", "open_exposures", "overdue", "exploited_open", "risk")} == \
        {"day": 1, "open_exposures": 3, "overdue": 0, "exploited_open": 0,
         "risk": 3 * 95 + 3 * 60 + 5 * 95}
    ok(libz.flag("A1", day=5), 200)
    s = libz.summary()
    assert (s["day"], s["exploited_open"], s["risk"]) == \
        (5, 2, 3 * 95 * 10 + 3 * 60 + 5 * 95 * 10)
    ok(libz.change("d2", day=9, criticality=1), 200)              # day 9 > fix_by 8
    s = libz.summary()
    assert (s["overdue"], s["risk"]) == (2, 3 * 95 * 50 + 3 * 60 + 1 * 95 * 50)
    ok(libz.scan("d1", day=10, packages={"libz": "1.2.0", "libq": "1.0.0"}), 200)
    s = libz.summary()
    assert (s["open_exposures"], s["overdue"], s["exploited_open"], s["risk"]) == \
        (2, 1, 1, 3 * 60 + 1 * 95 * 50)


def test_summary_empty(svc):
    s = svc.summary()
    assert (s["day"], s["open_exposures"], s["overdue"], s["exploited_open"], s["risk"]) == \
        (0, 0, 0, 0, 0)


def test_summary_matches_listing(many):
    ok(many.flag("A2", day=3), 200)
    rows = many.all_exposures(limit=500)
    s = many.summary()
    assert s["open_exposures"] == len(rows)
    assert s["exploited_open"] == sum(r["exploited"] for r in rows)
    assert s["overdue"] == sum(r["overdue"] for r in rows)
    crit = {"d1": 3, "d2": 5, "d3": 1}
    assert s["risk"] == sum(crit[r["deployment_id"]] * 50 * (10 if r["advisory_id"] == "A2"
                                                              else 1) for r in rows)
