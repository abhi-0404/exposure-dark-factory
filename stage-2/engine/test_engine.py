"""Unit tests of the engine, one per rule. Run: python -m pytest stage-1/engine -q"""
import unittest

from engine import DomainError, Engine, parse_version, range_ok
from engine.planner import baseline_plan, make_plan
from engine.rules import fix_by, weight


def fresh():
    return Engine.from_reset({
        "teams": [{"team_id": "t1", "token": "a"}, {"team_id": "t2", "token": "b"}],
        "deployments": [
            {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
            {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [1]}],
        "feed_token": "f", "scanner_token": "s", "ops_token": "o"})


def libz(eng, versions=("1.0.0", "1.1.0", "1.2.0", "1.10.0")):
    for v in versions:
        eng.release({"package": "libz", "version": v, "day": 0})


def advise(eng, aid="A1", ranges=(("1.0.0", "1.2.0"),), severity=75, day=0, package="libz"):
    return eng.publish_advisory({
        "advisory_id": aid, "package": package, "severity": severity, "likelihood": 100,
        "day": day, "ranges": [{"introduced": i, "fixed": f} for i, f in ranges]})


def scan(eng, dep, day, **packages):
    return eng.scan(dep, {"day": day, "packages": [{"package": p, "version": v}
                                                    for p, v in packages.items()]})


class Versions(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_version("1.10.0"), (1, 10, 0))
        self.assertGreater(parse_version("1.10.0"), parse_version("1.9.0"))
        for bad in ("01.0.0", "1.0", "1.0.0.0", "a.b.c", " 1.0.0", "1.0.0\n", "1234567890.0.0",
                    "-1.0.0", 1, None, "1..0"):
            self.assertIsNone(parse_version(bad), bad)
        self.assertEqual(parse_version("0.0.0"), (0, 0, 0))
        self.assertEqual(parse_version("123456789.0.0"), (123456789, 0, 0))

    def test_range(self):
        self.assertTrue(range_ok({"introduced": None, "fixed": None}))
        self.assertTrue(range_ok({"introduced": "1.0.0", "fixed": "1.0.1"}))
        self.assertFalse(range_ok({"introduced": "1.0.1", "fixed": "1.0.1"}))
        self.assertFalse(range_ok({"introduced": "1.0", "fixed": None}))


class Rules(unittest.TestCase):
    def test_fix_by_bands(self):
        self.assertEqual([fix_by(4, s) for s in (100, 90, 89, 70, 69, 40, 39, 0)],
                         [11, 11, 34, 34, 94, 94, 184, 184])

    def test_weight(self):
        self.assertEqual(weight(3, 75, None, 5, 30), 225)
        self.assertEqual(weight(3, 75, 5, 5, 30), 2250)
        self.assertEqual(weight(3, 75, 6, 5, 30), 225)
        self.assertEqual(weight(3, 75, 1, 31, 30), 11250)
        self.assertEqual(weight(3, 75, None, 30, 30), 225)


class Exposures(unittest.TestCase):
    def test_scan_opens_and_closes(self):
        eng = fresh()
        libz(eng)
        advise(eng)
        scan(eng, "d1", 4, libz="1.0.0")
        rows = eng.exposures()["exposures"]
        self.assertEqual(rows, [{"deployment_id": "d1", "advisory_id": "A1", "package": "libz",
                                 "version": "1.0.0", "opened_day": 4, "fix_by": 34,
                                 "exploited": False, "overdue": False}])
        scan(eng, "d1", 5, libz="1.1.0")        # still inside: same exposure, new version
        row = eng.exposures()["exposures"][0]
        self.assertEqual((row["version"], row["opened_day"]), ("1.1.0", 4))
        scan(eng, "d1", 6, libz="1.2.0")
        self.assertEqual(eng.exposures()["exposures"], [])
        scan(eng, "d1", 7, libz="1.0.0")        # a new exposure, new fix-by
        self.assertEqual(eng.exposures()["exposures"][0]["fix_by"], 37)

    def test_publication_opens(self):
        eng = fresh()
        libz(eng)
        scan(eng, "d2", 1, libz="1.10.0")
        advise(eng, ranges=((None, None),), severity=95, day=2)
        self.assertEqual(eng.exposures()["exposures"][0]["fix_by"], 9)

    def test_change_keeps_fix_by_and_moves_weight(self):
        eng = fresh()
        libz(eng)
        advise(eng)
        scan(eng, "d1", 0, libz="1.0.0")
        eng.change("d1", {"day": 3, "criticality": 5})
        self.assertEqual(eng.exposures()["exposures"][0]["fix_by"], 30)
        self.assertEqual(eng.summary()["risk"], 5 * 75)

    def test_summary_and_overdue(self):
        eng = fresh()
        libz(eng)
        advise(eng)
        scan(eng, "d1", 0, libz="1.0.0")
        eng.flag_exploited("A1", {"day": 1})
        self.assertEqual(eng.summary(), {"day": 1, "open_exposures": 1, "overdue": 0,
                                         "exploited_open": 1, "risk": 3 * 75 * 10})
        eng.release({"package": "libq", "version": "1.0.0", "day": 31})
        self.assertEqual(eng.summary()["risk"], 3 * 75 * 50)
        self.assertTrue(eng.exposures()["exposures"][0]["overdue"])

    def test_paging_and_team_filter(self):
        eng = fresh()
        libz(eng)
        for i in range(5):
            advise(eng, aid=f"A{i}")
        scan(eng, "d1", 0, libz="1.0.0")
        scan(eng, "d2", 0, libz="1.0.0")
        page = eng.exposures(limit=3)
        self.assertTrue(page["has_more"])
        rest = eng.exposures(after=("d1", "A2"), limit=100)
        self.assertEqual([r["advisory_id"] for r in rest["exposures"]][:2], ["A3", "A4"])
        self.assertEqual(len(rest["exposures"]), 7)
        self.assertEqual(len(eng.exposures(team_id="t2")["exposures"]), 5)
        self.assertEqual(len(eng.exposures(deployment_id="d1")["exposures"]), 5)
        exact = eng.exposures(limit=10)
        self.assertEqual((len(exact["exposures"]), exact["has_more"]), (10, False))


class Refusals(unittest.TestCase):
    def assert_refused(self, code, fn, *args):
        with self.assertRaises(DomainError) as got:
            fn(*args)
        self.assertEqual(got.exception.code, code)

    def test_state_refusals(self):
        eng = fresh()
        libz(eng)
        self.assert_refused("already_released", eng.release,
                            {"package": "libz", "version": "1.0.0", "day": 0})
        advise(eng)
        self.assert_refused("already_exists", advise, eng)
        eng.flag_exploited("A1", {"day": 2})
        self.assert_refused("already_exploited", eng.flag_exploited, "A1", {"day": 2})
        self.assert_refused("stale_time", eng.release,
                            {"package": "libz", "version": "9.0.0", "day": 1})
        self.assert_refused("unknown_release", lambda: scan(eng, "d1", 2, libz="9.9.9"))
        eng.plan({"day": 3, "slots": 1})
        self.assert_refused("already_planned", eng.plan, {"day": 3, "slots": 1})

    def test_refusal_changes_nothing(self):
        eng = fresh()
        libz(eng)
        before = eng.export_state()
        with self.assertRaises(DomainError):
            eng.scan("d1", {"day": 5, "packages": [{"package": "libz", "version": "1.0.0"},
                                                   {"package": "libq", "version": "1.0.0"}]})
        self.assertEqual(eng.export_state(), before)

    def test_tokens(self):
        eng = fresh()
        self.assertEqual(eng.give_token({"team_id": "t1", "token": "n", "day": 0}),
                         {"token": {"team_id": "t1", "day": 0}})
        self.assertIsNone(eng.caller_for_token("a"))
        self.assertEqual(eng.caller_for_token("n"), "team:t1")
        for taken in ("a", "n", "o"):
            self.assert_refused("token_taken", eng.give_token,
                                {"role": "feed", "token": taken, "day": 0})
        self.assert_refused("not_found", eng.give_token,
                            {"team_id": "t9", "token": "z", "day": 0})
        eng.give_token({"role": "scanner", "token": "s2", "day": 0})
        self.assertEqual(eng.caller_for_token("s2"), "scanner")
        self.assertIsNone(eng.caller_for_token("s"))


def check_rules(eng, day, slots, plan):
    """Rules 3 and 4 of spec §1, independently of the planner."""
    done = set()
    for u in plan:
        dep = eng.deployments[u["deployment_id"]]
        assert day % 7 in dep["windows"]
        running = dep["packages"][u["package"]]
        assert parse_version(u["version"]) > parse_version(running)
        assert (u["package"], u["version"]) in eng.release_days
        assert (u["deployment_id"], u["package"]) not in done
        done.add((u["deployment_id"], u["package"]))
    assert len(plan) <= slots
    if len(plan) < slots:
        for d, held in eng.open.items():
            if day % 7 not in eng.deployments[d]["windows"]:
                continue
            for a, e in held.items():
                if (d, e["package"]) in done:
                    continue
                ranges = eng._compiled[a]  # pylint: disable=protected-access
                from engine import inside  # pylint: disable=import-outside-toplevel
                closers = [t for v, t in eng.releases[e["package"]]
                           if v > parse_version(e["version"]) and not inside(v, ranges)]
                assert not closers, (d, a, closers)


class Plans(unittest.TestCase):
    def setUp(self):
        eng = fresh()
        libz(eng)
        eng.release({"package": "libq", "version": "2.0.0", "day": 0})
        eng.release({"package": "libq", "version": "2.1.0", "day": 0})
        advise(eng, "A1", (("1.0.0", "1.2.0"),), 75)
        advise(eng, "A2", (("1.0.0", "1.10.0"),), 95)
        advise(eng, "Q1", ((None, "2.1.0"),), 50, package="libq")
        scan(eng, "d1", 0, libz="1.0.0", libq="2.0.0")
        scan(eng, "d2", 0, libz="1.1.0")
        self.eng = eng

    def test_rules_hold_for_every_slot_count(self):
        for slots in range(0, 4):
            for fn in (make_plan, baseline_plan):
                check_rules(self.eng, 0, slots, fn(self.eng, 0, slots))
        on_day_1 = make_plan(self.eng, 1, 5)              # only d2 has window 1
        self.assertEqual([u["deployment_id"] for u in on_day_1], ["d2"])
        check_rules(self.eng, 1, 5, on_day_1)

    def test_best_version_closes_both(self):
        plan = make_plan(self.eng, 0, 1)
        self.assertEqual(plan, [{"deployment_id": "d1", "package": "libz", "version": "1.10.0"}])
        self.assertEqual(baseline_plan(self.eng, 0, 1),
                         [{"deployment_id": "d1", "package": "libz", "version": "1.10.0"}])

    def test_baseline_oldest_closer(self):
        self.eng.publish_advisory({"advisory_id": "B", "package": "libz", "severity": 100,
                                   "likelihood": 1, "day": 0,
                                   "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}]})
        self.assertEqual(baseline_plan(self.eng, 0, 1)[0]["version"], "1.1.0")

    def test_plan_is_recorded(self):
        got = self.eng.plan({"day": 0, "slots": 2})["plan"]
        self.assertEqual((got["day"], got["slots"], len(got["upgrades"])), (0, 2, 2))
        self.assertEqual(self.eng.exposures()["exposures"][0]["version"], "1.0.0")


class Transfer(unittest.TestCase):
    def test_round_trip(self):
        eng = fresh()
        libz(eng)
        advise(eng)
        scan(eng, "d1", 2, libz="1.0.0")
        eng.give_token({"role": "feed", "token": "f2", "day": 2})
        eng.plan({"day": 3, "slots": 1})
        doc = eng.export_state()
        back = Engine.import_state(doc)
        self.assertEqual(back.export_state(), doc)
        self.assertEqual(back.summary(), eng.summary())
        self.assertEqual(back.caller_for_token("f2"), "feed")
        with self.assertRaises(DomainError):
            back.give_token({"role": "scanner", "token": "f", "day": 3})

    def test_foreign_documents(self):
        for doc in ({}, [], {"format": "x"}, {"format": "exposure-engine/1"}, None, "s"):
            with self.assertRaises(ValueError):
                Engine.import_state(doc)


if __name__ == "__main__":
    unittest.main()
