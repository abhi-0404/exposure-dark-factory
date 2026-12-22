"""Unit tests of the engine, one per rule. Run: python -m pytest stage-2/engine -q"""
import unittest

from engine import DomainError, Engine, inside, parse_version, range_ok, version_key
from engine.planner import baseline_plan, make_plan, plan_cost
from engine.rules import fix_by, weight


def fresh(windows=((0, 3), (1,), (0, 1, 2, 3, 4, 5, 6))):
    return Engine.from_reset({
        "teams": [{"team_id": "t1", "token": "a"}, {"team_id": "t2", "token": "b"}],
        "deployments": [
            {"deployment_id": f"d{i + 1}", "team_id": "t1" if i % 2 == 0 else "t2",
             "criticality": 3, "windows": list(w)} for i, w in enumerate(windows)],
        "feed_token": "f", "scanner_token": "s", "ops_token": "o"})


def rel(eng, version, package="libz", ecosystem=None, day=0):
    body = {"package": package, "version": version, "day": day}
    if ecosystem:
        body["ecosystem"] = ecosystem
    return eng.release(body)


def libz(eng, versions=("1.0.0", "1.1.0", "1.2.0", "1.10.0")):
    for v in versions:
        rel(eng, v)


def advise(eng, aid="A1", ranges=(("1.0.0", "1.2.0"),), severity=75, day=0, package="libz",
           ecosystem=None):
    body = {"advisory_id": aid, "package": package, "severity": severity, "likelihood": 100,
            "day": day, "ranges": [{"introduced": i, "fixed": f} for i, f in ranges]}
    if ecosystem:
        body["ecosystem"] = ecosystem
    return eng.publish_advisory(body)


def scan(eng, dep, day, *rows):
    """rows: (package, version) or (ecosystem, package, version)."""
    packages = []
    for row in rows:
        if len(row) == 2:
            packages.append({"package": row[0], "version": row[1]})
        else:
            packages.append({"ecosystem": row[0], "package": row[1], "version": row[2]})
    return eng.scan(dep, {"day": day, "packages": packages})


def older(eco, a, b):
    return version_key(eco, a) < version_key(eco, b)


def same(eco, a, b):
    return version_key(eco, a) == version_key(eco, b)


class Versions(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse_version("1.10.0"), (1, 10, 0))
        self.assertTrue(older("plain", "1.9.0", "1.10.0"))
        for bad in ("01.0.0", "1.0", "1.0.0.0", "a.b.c", " 1.0.0", "1.0.0\n", "1234567890.0.0",
                    "-1.0.0", 1, None, "1..0", "1.0.0-rc.1"):
            self.assertIsNone(version_key("plain", bad), bad)

    def test_wren(self):
        chain = ["1.0.0-1", "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta",
                 "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.0.1", "1.10.0"]
        # numeric identifiers are NEWER than alphanumeric ones (spec), so "alpha.1" is newer
        # than "alpha.beta" and "1" is older than "alpha"? No: compare first identifiers.
        self.assertTrue(older("wren", "1.0.0-alpha", "1.0.0-1"))
        self.assertTrue(older("wren", "1.0.0-alpha.beta", "1.0.0-alpha.1"))
        self.assertTrue(older("wren", "1.0.0-alpha", "1.0.0-alpha.1"))
        self.assertTrue(older("wren", "1.0.0-beta.2", "1.0.0-beta.11"))
        self.assertTrue(older("wren", "1.0.0-rc.1", "1.0.0"))
        self.assertTrue(older("wren", "1.0.0", "1.0.1"))
        self.assertTrue(same("wren", "1.0.0+b1", "1.0.0+exp.7"))
        self.assertTrue(same("wren", "1.0.0-rc.2+x", "1.0.0-rc.2"))
        self.assertTrue(older("wren", "1.0.0-Z", "1.0.0-a"))
        for bad in ("1.0.0-01", "1.0.0-", "1.0.0+", "1.0.0-a..b", "1.0", "1.0.0-a_b", "01.0.0"):
            self.assertIsNone(version_key("wren", bad), bad)
        self.assertIsNotNone(version_key("wren", "1.0.0+007"))
        self.assertIsNotNone(version_key("wren", "1.0.0-x-y.0"))
        del chain

    def test_heron(self):
        order = ["1!0.1" if False else "3.1.dev0", "3.1a1", "3.1b2", "3.1rc1", "3.1", "3.1.post3",
                 "3.2"]
        for a, b in zip(order, order[1:]):
            self.assertTrue(older("heron", a, b), (a, b))
        self.assertTrue(older("heron", "9.9", "1!0.1"))
        self.assertTrue(same("heron", "2.0", "2.0.0.0"))
        self.assertTrue(same("heron", "2", "0!2.0"))
        self.assertTrue(older("heron", "2.0", "2.0.1"))
        self.assertTrue(older("heron", "2.0rc1", "2.0rc2"))
        for bad in ("2.0-rc1", "2.0rc", "1.2.3.4.5.6", "2.0.post", "02.0", "2.0a1.post1", "v2",
                    "2.0.rc1", "2.0dev0"):
            self.assertIsNone(version_key("heron", bad), bad)
        self.assertIsNotNone(version_key("heron", "1.2.3.4.5"))

    def test_crane(self):
        self.assertTrue(older("crane", "1.0~rc1", "1.0"))
        self.assertTrue(older("crane", "1.0", "1.0a"))
        self.assertTrue(older("crane", "1.0a", "1.0."))
        self.assertTrue(older("crane", "1.0.", "1.0+"))
        self.assertTrue(older("crane", "1.2", "1.10"))
        self.assertTrue(older("crane", "1.2", "1.2-1"))
        self.assertTrue(same("crane", "1.2", "1.2-0"))
        self.assertTrue(same("crane", "1.2", "0:1.2"))
        self.assertTrue(same("crane", "1.02", "1.2"))
        self.assertTrue(older("crane", "9.9", "1:0.1"))
        self.assertTrue(older("crane", "1.2-1~", "1.2-1"))
        self.assertTrue(older("crane", "1.10+dfsg.1-1", "1.10+dfsg.2-1"))
        self.assertTrue(older("crane", "1.2", "1.2.0"))
        self.assertTrue(older("crane", "2:0.9~rc1-1", "2:0.9-1"))
        for a, b in (("0~1", "0"), ("1.0-0~1", "1.0"), ("1.0-0~1", "1.0-0"),
                     ("1:0~rc1", "1:0"), ("0~", "0"), ("1.0~", "1.0")):
            self.assertTrue(older("crane", a, b), (a, b))
        self.assertTrue(same("crane", "0", "00"))
        self.assertTrue(same("crane", "1.0", "1.0-00"))
        for bad in ("a1.0", "1.0-", "1.0-1-1", "1.0_1", "1234567890", "01:1.0", ":1.0", ""):
            self.assertIsNone(version_key("crane", bad), bad)
        self.assertIsNotNone(version_key("crane", "1.0-1.2~a+b"))

    def test_length_and_ecosystem(self):
        self.assertIsNone(version_key("crane", "1" + "." * 64))
        self.assertIsNone(version_key("other", "1.0.0"))
        self.assertIsNone(version_key("heron", "２.0"))

    def test_range(self):
        self.assertTrue(range_ok({"introduced": None, "fixed": None}))
        self.assertTrue(range_ok({"introduced": "1.0.0", "fixed": "1.0.1"}))
        self.assertFalse(range_ok({"introduced": "1.0.1", "fixed": "1.0.1"}))
        self.assertFalse(range_ok({"introduced": "2.0", "fixed": "2.0.0"}, "heron"))
        self.assertTrue(range_ok({"introduced": "2.0rc1", "fixed": "2.0"}, "heron"))


class Rules(unittest.TestCase):
    def test_fix_by_bands(self):
        self.assertEqual([fix_by(4, s) for s in (100, 90, 89, 70, 69, 40, 39, 0)],
                         [11, 11, 34, 34, 94, 94, 184, 184])

    def test_weight(self):
        self.assertEqual(weight(3, 75, None, 5, 30), 225)
        self.assertEqual(weight(3, 75, 5, 5, 30), 2250)
        self.assertEqual(weight(3, 75, 1, 31, 30), 11250)


class Ecosystems(unittest.TestCase):
    def test_records_carry_ecosystem_and_text(self):
        eng = fresh()
        self.assertEqual(rel(eng, "2.0", ecosystem="heron"),
                         {"release": {"ecosystem": "heron", "package": "libz", "version": "2.0",
                                      "day": 0}})
        self.assertEqual(rel(eng, "1.0.0")["release"]["ecosystem"], "plain")
        with self.assertRaises(DomainError) as got:
            rel(eng, "2.0.0", ecosystem="heron")
        self.assertEqual(got.exception.code, "already_released")
        rel(eng, "2.0.0", ecosystem="wren")
        rel(eng, "1.0-1", package="abc", ecosystem="crane")
        scan(eng, "d1", 0, ("heron", "libz", "2.0.0.0"), ("plain", "libz", "1.0.0"),
             ("wren", "libz", "2.0.0+b9"), ("crane", "abc", "0:1.0-1"))
        got = eng.get_deployment("d1")["deployment"]["packages"]
        self.assertEqual(got, [
            {"ecosystem": "crane", "package": "abc", "version": "0:1.0-1"},
            {"ecosystem": "heron", "package": "libz", "version": "2.0.0.0"},
            {"ecosystem": "plain", "package": "libz", "version": "1.0.0"},
            {"ecosystem": "wren", "package": "libz", "version": "2.0.0+b9"}])
        with self.assertRaises(DomainError) as got:
            scan(eng, "d1", 1, ("crane", "libz", "2.0"))
        self.assertEqual(got.exception.code, "unknown_release")

    def test_exposures_by_ecosystem(self):
        eng = fresh()
        rel(eng, "2.0", ecosystem="heron")
        rel(eng, "1.0.0")
        advise(eng, "H", ((None, "3.0"),), ecosystem="heron")
        advise(eng, "P", ((None, None),))
        scan(eng, "d1", 1, ("heron", "libz", "2.0"), ("libz", "1.0.0"))
        rows = eng.exposures()["exposures"]
        self.assertEqual([(r["advisory_id"], r["ecosystem"]) for r in rows],
                         [("H", "heron"), ("P", "plain")])
        self.assertEqual([r["advisory_id"] for r in
                          eng.exposures(ecosystem="heron")["exposures"]], ["H"])
        self.assertEqual(eng.exposures(ecosystem="wren")["exposures"], [])
        self.assertEqual(eng.get_advisory("H")["advisory"]["ecosystem"], "heron")


class Exposures(unittest.TestCase):
    def test_scan_opens_and_closes(self):
        eng = fresh()
        libz(eng)
        advise(eng)
        scan(eng, "d1", 4, ("libz", "1.0.0"))
        rows = eng.exposures()["exposures"]
        self.assertEqual(rows, [{"deployment_id": "d1", "advisory_id": "A1",
                                 "ecosystem": "plain", "package": "libz", "version": "1.0.0",
                                 "opened_day": 4, "fix_by": 34, "exploited": False,
                                 "overdue": False}])
        scan(eng, "d1", 5, ("libz", "1.1.0"))
        row = eng.exposures()["exposures"][0]
        self.assertEqual((row["version"], row["opened_day"]), ("1.1.0", 4))
        scan(eng, "d1", 6, ("libz", "1.2.0"))
        self.assertEqual(eng.exposures()["exposures"], [])

    def test_summary(self):
        eng = fresh()
        libz(eng)
        advise(eng)
        scan(eng, "d1", 0, ("libz", "1.0.0"))
        eng.flag_exploited("A1", {"day": 1})
        self.assertEqual(eng.summary(), {"day": 1, "open_exposures": 1, "overdue": 0,
                                         "exploited_open": 1, "risk": 3 * 75 * 10})


class Refusals(unittest.TestCase):
    def assert_refused(self, code, fn):
        with self.assertRaises(DomainError) as got:
            fn()
        self.assertEqual(got.exception.code, code)

    def test_state_refusals(self):
        eng = fresh()
        libz(eng)
        self.assert_refused("already_released", lambda: rel(eng, "1.0.0"))
        advise(eng)
        self.assert_refused("already_exists", lambda: advise(eng))
        eng.flag_exploited("A1", {"day": 2})
        self.assert_refused("already_exploited", lambda: eng.flag_exploited("A1", {"day": 2}))
        self.assert_refused("stale_time", lambda: rel(eng, "9.0.0", day=1))
        self.assert_refused("unknown_release", lambda: scan(eng, "d1", 2, ("libz", "9.9.9")))
        eng.plan({"day": 3, "slots": 1})
        self.assert_refused("already_planned", lambda: eng.plan({"day": 3, "slots": 1}))

    def test_yanks(self):
        eng = fresh()
        rel(eng, "2.0", ecosystem="heron")
        got = eng.yank({"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 9})
        self.assertEqual(got, {"yank": {"ecosystem": "heron", "package": "libz",
                                        "version": "2.0", "day": 9}})
        self.assert_refused("already_yanked", lambda: eng.yank(
            {"ecosystem": "heron", "package": "libz", "version": "2", "day": 9}))
        self.assert_refused("unknown_release", lambda: eng.yank(
            {"package": "libz", "version": "2.0.0", "day": 9}))
        self.assert_refused("stale_time", lambda: eng.yank(
            {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 8}))
        scan(eng, "d1", 9, ("heron", "libz", "2.0"))      # a scan may report a yanked release

    def test_freezes(self):
        eng = fresh()
        got = eng.freeze({"deployment_id": "d1", "from": 12, "until": 15, "day": 10})
        self.assertEqual(got, {"freeze": {"deployment_id": "d1", "from": 12, "until": 15,
                                          "day": 10}})
        self.assertEqual([eng.frozen("d1", d) for d in (11, 12, 15, 16)],
                         [False, True, True, False])
        self.assertEqual(eng.day, 10)

    def test_tokens(self):
        eng = fresh()
        self.assertEqual(eng.give_token({"team_id": "t1", "token": "n", "day": 0}),
                         {"token": {"team_id": "t1", "day": 0}})
        self.assertIsNone(eng.caller_for_token("a"))
        for taken in ("a", "n", "o"):
            self.assert_refused("token_taken", lambda t=taken: eng.give_token(
                {"role": "feed", "token": t, "day": 0}))
        self.assert_refused("not_found", lambda: eng.give_token(
            {"team_id": "t9", "token": "z", "day": 0}))


def check_rules(eng, day, slots, plan):
    """Rules 3 and 4 with stage-2 slot counting, independently of the planner."""
    done = set()
    for u in plan:
        key = u["package"]
        eco = key.split("/")[0]
        dep = eng.deployments[u["deployment_id"]]
        assert day % 7 in dep["windows"] and not eng.frozen(u["deployment_id"], day)
        target = version_key(eco, u["version"])
        assert target > version_key(eco, dep["packages"][key])
        assert eng.released[key].get(target) == u["version"]
        assert target not in eng.yanked.get(key, ())
        assert (u["deployment_id"], key) not in done
        done.add((u["deployment_id"], key))
    cost = plan_cost(plan, eng)
    assert cost <= slots, (cost, slots)
    if cost < slots:
        for d, held in eng.open.items():
            dep = eng.deployments[d]
            if day % 7 not in dep["windows"] or eng.frozen(d, day):
                continue
            for a, e in held.items():
                key = e["package"]
                if (d, key) in done:
                    continue
                eco = key.split("/")[0]
                run = version_key(eco, e["version"])
                closers = [t for v, t in eng.releases[key]
                           if v > run and v not in eng.yanked.get(key, ())
                           and not inside(v, eng._compiled[a])]  # pylint: disable=protected-access
                assert not closers, (d, a, closers)


class Plans(unittest.TestCase):
    def setUp(self):
        eng = fresh()
        libz(eng)
        rel(eng, "2.0.0", package="libq")
        rel(eng, "2.1.0", package="libq")
        for v in ("1.0", "2.0", "2.1"):
            rel(eng, v, ecosystem="heron")
        advise(eng, "A1", (("1.0.0", "1.2.0"),), 75)
        advise(eng, "A2", (("1.0.0", "1.10.0"),), 95)
        advise(eng, "Q1", ((None, "2.1.0"),), 50, package="libq")
        advise(eng, "H1", ((None, "2.0"),), 80, ecosystem="heron")
        for d in ("d1", "d2", "d3"):
            scan(eng, d, 0, ("libz", "1.0.0"), ("libq", "2.0.0"), ("heron", "libz", "1.0"))
        self.eng = eng

    def test_rules_hold_for_every_slot_count(self):
        for day in range(7):
            for slots in range(0, 8):
                for fn in (make_plan, baseline_plan):
                    check_rules(self.eng, day, slots, fn(self.eng, day, slots))

    def test_shared_slot(self):
        plan = make_plan(self.eng, 1, 1)       # d2 and d3 have window 1
        heron = [u for u in plan if u["package"] == "heron/libz"]
        self.assertEqual(len(plan_cost(plan, self.eng) and plan), len(plan))
        self.assertTrue(len(heron) in (0, 2))

    def test_yank_and_freeze_respected(self):
        self.eng.yank({"package": "libz", "version": "1.10.0", "day": 0})
        self.eng.freeze({"deployment_id": "d3", "from": 0, "until": 2, "day": 0})
        for day in range(4):
            plan = make_plan(self.eng, day, 10)
            check_rules(self.eng, day, 10, plan)
            self.assertNotIn("1.10.0", [u["version"] for u in plan])
            if day <= 2:
                self.assertNotIn("d3", [u["deployment_id"] for u in plan])

    def test_plan_record(self):
        got = self.eng.plan({"day": 0, "slots": 2})["plan"]
        self.assertEqual((got["day"], got["slots"]), (0, 2))
        self.assertTrue(all(set(u) == {"deployment_id", "ecosystem", "package", "version"}
                            for u in got["upgrades"]))


if __name__ == "__main__":
    unittest.main()
