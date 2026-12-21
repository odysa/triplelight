"""Mutate every logical field and verify the constructive path witnesses."""
import unittest

from .repacking_report import (ROOT, SOURCES, extract, graph, path, plan,
                                results, verify_curve, verify_grid, verify_joins, verify_public)


class SpillRepacking(unittest.TestCase):
    def test_complete_replacement_matrix(self):
        summary = results()
        self.assertEqual(summary["public"], 24)
        self.assertEqual(summary["curve"]["charges"], [0, 19152, 50400, 52704])
        self.assertEqual(summary["curve"]["mixtures"], 969)
        self.assertGreater(summary["grid"],1000)
        self.assertEqual(summary["graph"], graph())
        self.assertEqual(summary["graph"]["starts"],22666)
        self.assertEqual(summary["graph"]["two"],4710)
        expected = {
            "primary": [19,19,19,19,19],
            "boundaries": [15,16,16,16,16],
            "price": [3,3,5,3,5],
            "via": [2,2,2,4,4],
            "jump": [0,1,3,5,5],
            "risk": [2,4,6,4,6],
        }
        for name, counts in expected.items():
            cohort = summary["cohorts"][name]
            self.assertEqual(cohort["completed"],counts)
            self.assertFalse(cohort["lost"])

    def test_each_transfer_and_fallback(self):
        cells = verify_joins((ROOT / "repacking.tsv").read_text())
        via = cells["via",185,399,249]
        self.assertEqual(path(via["single_credit"]),[399])
        self.assertEqual(path(via["double_credit"]),[399,699])
        for mode in plan.FAULTS:
            r = via[mode]
            second = mode.endswith("_second")
            self.assertEqual(r["failed"], (699 if second else 399)*48)
            self.assertEqual(r["committed"], 399*48 if second else 0)
            self.assertEqual(r["status"]=="ok",second)
        risk = cells["risk",256,513,1]
        self.assertEqual(path(risk["double_credit"]),[549])
        self.assertEqual(path(risk["unguarded"]),[513,564])
        self.assertEqual(risk["prior"]["status"],"ok")
        self.assertEqual(risk["unguarded_fail"]["status"],"limit")
        small = cells["small",185,2,0]
        self.assertEqual(path(small["uncapped"]),[298])
        self.assertEqual(path(small["double_credit"]),[])

    def test_the_old_charge_stays_live_until_commit(self):
        self.assertEqual(plan.peak(510,551,510,False),64152)
        self.assertEqual(plan.peak(510,551,510,True),63168)
        cells = verify_joins((ROOT / "repacking.tsv").read_text())
        case = cells["price",64,510,162]
        # Even the smallest destination needs 24,480 header bytes.
        # With no improving path affordable the request instead targets
        # the unconstrained optimum of 788 slots.
        self.assertEqual(case["double"]["denied"],788*48)
        self.assertEqual(case["double_credit"]["committed"],24480)
        self.assertEqual(case["double_credit"]["rows"],672)

    def test_all_receipts_fail_closed(self):
        for source, suffix, verify in (("joins","",verify_joins), ("grid","-grid",verify_grid),
                                       ("public","-public",verify_public), ("curve","-curve",verify_curve)):
            original = (ROOT / f"repacking{suffix}.tsv").read_text()
            rows = original.splitlines()
            marker = SOURCES[source][0]
            log = "\n".join("test ... "+marker+row for row in rows[1:])
            self.assertEqual(extract(log,source)+"\n",original)
            for damaged in (log+" extra",log+"\n"+log,""):
                with self.assertRaises(ValueError):
                    extract(damaged,source)
            for damaged in ("\n".join(rows[:-1]), original+rows[1], original.rstrip()+"1"):
                with self.assertRaises(ValueError):
                    verify(damaged)
        lines = (ROOT / "repacking.tsv").read_text().splitlines()
        for i in range(len(SOURCES["joins"][1])):
            bad = lines[1].split("\t")
            bad[i] += "1"
            with self.assertRaises(ValueError):
                verify_joins("\n".join([lines[0],"\t".join(bad),*lines[2:]]))
