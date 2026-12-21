"""Independent checks for cancellation charges and first overflowing records."""
import unittest

from .tentative_report import (
    ROOT, SOURCES, bound, extract, plan, results, verify_interrupt, verify_joins,
    verify_last, verify_public,
)


class TentativeSpill(unittest.TestCase):
    def test_fixed_matrix(self):
        report = results()
        self.assertEqual(report["public"], 18)
        self.assertEqual(report["interruptions"], 5)
        self.assertEqual(report["witness"]["checks"], 96512)
        self.assertEqual(len(report["failures"]), 19)
        self.assertEqual(report["cohorts"]["primary"]["tentative"]["headers"], 0)
        for mode, expected in zip(plan.MODES, (
            (80,0,0,2647200,0,0),
            (80,76,49,1809600,332504,389264),
            (80,72,47,1834368,301800,356304),
            (80,35,29,2334000,158912,191864),
        ),strict=True):
            row = report["all"][mode]
            fields = ("completed","trials","rewinds","headers","repeated_consumed","repeated_fetched")
            self.assertEqual(tuple(row[name] for name in fields),expected)

    def test_matched_final_record(self):
        cells = verify_joins((ROOT/"tentative.tsv").read_text())
        early = cells["via",185,399,117,"front"]["tentative"]
        last = cells["via",185,399,117,"back"]["tentative"]
        self.assertEqual(early["trial_records"],185+39)
        self.assertEqual(early["trial_consumed"],185*32+39*8)
        self.assertEqual(early["trial_fetched"],7400)
        self.assertEqual(last["trial_consumed"],7400)
        self.assertEqual(last["replay_consumed"],7400)
        self.assertEqual(last["discarded"],115)
        for key in ("admitted","peak","committed","discarded","rows"):
            self.assertEqual(last[key],early[key])
        for mode in plan.FAULTS:
            trial = cells["via",185,399,249,"front"][mode]
            second = mode.endswith("_second")
            self.assertEqual(trial["rewinds"],1)
            self.assertEqual(trial["status"]=="ok",second)
            self.assertEqual(trial["failed"],(699 if second else 399)*48)
            # The no-hit probe needs no allocation. A deliberately
            # faulty allocator has no opportunity to fail.
            no_hits = cells["via",185,399,0,"front"][mode]
            self.assertEqual(no_hits["requested"],0)
            self.assertEqual(no_hits["status"],"ok")

    def test_no_room_for_a_trial_and_a_retained_restart(self):
        cells = verify_joins((ROOT/"tentative.tsv").read_text())
        blocked = cells["edge",469,513,0,"front"]["tentative"]
        self.assertEqual(blocked["trials"],0)
        self.assertEqual(blocked["committed"],513*48)
        narrow = cells["shifted",256,513,2,"back"]["tentative"]
        self.assertEqual(narrow["retained"],3976+2*3616)
        self.assertEqual(narrow["trial_records"],512)
        self.assertEqual(narrow["trial_consumed"],10240)
        self.assertEqual(narrow["discarded"],1)
        self.assertEqual(narrow["selected"],3)

    def test_equalizer(self):
        for weight in (0,1,4,255):
            prob,regret = bound.equalizer(weight)
            self.assertEqual(prob*weight*10240,regret)
            self.assertEqual((1-prob)*26352,regret)
            self.assertLessEqual(regret,min(26352,10240*weight))

    def test_fail_closed(self):
        for source, suffix, verify in (
            ("joins","",verify_joins),("interrupt","-interrupt",verify_interrupt),
            ("public","-public",verify_public),("last","-last",verify_last)
        ):
            original = (ROOT/f"tentative{suffix}.tsv").read_text()
            lines = original.splitlines()
            marker = SOURCES[source][0]
            captured = "\n".join("test ... "+marker+line for line in lines[1:])
            self.assertEqual(extract(captured,source)+"\n",original)
            for bad in (captured+" extra",captured+"\n"+captured,""):
                with self.assertRaises(ValueError):
                    extract(bad,source)
            for bad in (original+lines[-1],"\n".join(lines[:-1]),original.rstrip()+"1"):
                with self.assertRaises(ValueError):
                    verify(bad)
            for j in range(len(SOURCES[source][1])):
                row = lines[1].split("\t")
                row[j]+="1"
                with self.assertRaises(ValueError):
                    verify("\n".join([lines[0],"\t".join(row),*lines[2:]]))
