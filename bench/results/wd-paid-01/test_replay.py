"""Mutation controls for the 148 visible assignments."""
from collections import Counter
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


class Audit(unittest.TestCase):
    def setUp(self):
        self.packet = r.load()

    def reject(self):
        with self.assertRaises(ValueError):
            r.verification(self.packet)

    def test_complete(self):
        arms = r.verification(self.packet)
        self.assertEqual(len(arms), 10)
        complete = [q for q in self.packet["attempts"] if q["outcome"] == 0]
        self.assertEqual(len(complete), 102)
        self.assertEqual(sum(q["matched_rows"] for q in complete), 278510)

    def test_lost_attempt(self):
        self.packet["attempts"].pop()
        self.reject()

    def test_censored_row(self):
        self.packet["attempts"][1]["matched_rows"] = 0
        self.reject()

    def test_bad_gate(self):
        self.packet["attempts"][0]["source"] = 0
        self.reject()

    def test_missing_restarts(self):
        self.packet["sessions"][1]["workers"] = 1
        self.reject()

    def test_wrong_arm(self):
        self.packet["attempts"][61]["arm"] = 4
        self.reject()

    def test_no_trace(self):
        self.packet["markers"].pop(7)
        self.reject()

    def test_false_eligibility(self):
        self.packet["markers"][9]["batch"] = 0
        self.reject()

    def test_false_physical(self):
        self.packet["markers"][6]["physical"] = 3
        self.reject()

    def test_changed_counter(self):
        next(m for m in self.packet["markers"] if m["physical"] == 3)["work"] += 1
        self.reject()

    def test_gate_reference(self):
        self.packet["attempts"][17]["source"] = 0
        self.reject()


class SourceChecks(unittest.TestCase):
    def setUp(self):
        self.data = r.o.read()
        self.ids = self.data["sessions"][0]
        self.http = self.data["sessions"][1]
        self.a = self.data["sessions"][2]
        self.b = self.data["sessions"][4]

    def reject(self):
        with self.assertRaises((ValueError, KeyError)):
            r.outputs(self.data)

    def test_offline_replay(self):
        outputs, packet = r.outputs(self.data)
        for name, body in outputs.items():
            self.assertEqual((r.ROOT / name).read_bytes(), body.encode("utf-8"))
        svg = ElementTree.fromstring(outputs["activation.svg"])
        self.assertEqual(svg.get("role"), "img")
        self.assertEqual(Counter(t["physical"] for t in packet["markers"]), {0: 64, 1: 8, 2: 8, 3: 8})
        self.assertEqual(Counter(t["batch"] for t in packet["markers"]), {0: 80, 1: 4, 2: 4})
        self.assertEqual(sum(t["workers"] for t in packet["sessions"]), 17)

    def test_paid_charges(self):
        markers = r.load()["markers"]
        charges = Counter()
        for t in markers:
            if t["physical"] == 3:
                visible = sum(t[k] for k in r.CHAIN[2:])
                charges[t["slot"], visible, t["work"] - visible] += 1
        self.assertEqual(charges, {(6, 332, 78): 4, (8, 2368, 654): 4})
        self.assertEqual(sum(t["physical"] == 0 and t["anchored_chain"] for t in markers), 8)

    def test_worker_envelope(self):
        workers = list(r.starts(self.data))
        self.assertEqual(len(workers), 17)
        self.assertEqual(sum(w["last_slot"] - w["first_slot"] + 1 for w in workers), 148)
        self.assertEqual(sum(w["reason"] == "oversized_bytes" for w in workers), 7)
        self.assertTrue(all(w["exit"] == -15 and w["oom_kills"] == 0 for w in workers))
        for mode, size in (("ids", 8939945984), ("http", 9036546048)):
            high = max((w for w in workers if w["interface"] == mode), key=lambda x: x["peak_bytes"])
            self.assertEqual((high["arm"], high["peak_bytes"]), ("A", size))

    def test_independent_contrasts(self):
        observations = r.o.project(self.data)
        cells = r.verification(observations)
        pairs = list(r.assignments(self.data, cells))
        self.assertEqual(len(pairs), 74)
        self.assertEqual(len({x["case"] for x in pairs}), 40)
        self.assertEqual(sum(p["matched_rows"] == 0 for p in pairs), 19)
        rows = list(r.contrasts(cells))
        self.assertEqual(len(rows), 8)
        for x in rows:
            self.assertEqual(x["both_matched"] + x["both_failed"] + x["gains"] + x["losses"], 11)
            self.assertEqual(x["losses"], 0)
            if x["added"] == "memory_chain":
                self.assertEqual((x["gains"], x["gained_rows"], x["gained_cases"]),
                                 (2, 297, "c2rpqs/462,paths/128"))
            else:
                self.assertEqual((x["gains"], x["gained_rows"], x["gained_cases"]), (1, 1134, "c2rpqs/176"))

    def test_frozen_assignment(self):
        self.data["sessions"][3:5] = reversed(self.data["sessions"][3:5])
        self.reject()

    def test_new_setting_on_control(self):
        self.a["options"]["memory_chain"] = "paid-pivots"
        self.reject()

    def test_no_physical_key(self):
        del self.b["options"]["chain"]
        self.reject()

    def test_no_control_verification(self):
        self.a["checked_budget"] = False
        self.reject()

    def test_wrong_reference(self):
        self.data["refs"][17]["rows"] = 1
        self.reject()

    def test_reference_origin(self):
        self.data["refs"][0]["source"] = "mapped-hdt"
        self.reject()

    def test_changed_empty(self):
        self.b["samples"][0]["typed_rows"] = None
        self.reject()

    def test_false_match(self):
        self.ids["samples"][17]["reference"] = "match"
        self.reject()

    def test_capped_count(self):
        self.ids["samples"][1]["id_rows"] = 100000
        self.reject()

    def test_abort_continued_on_same_worker(self):
        self.http["samples"][2]["start"] = 1
        self.reject()

    def test_group_kill(self):
        self.b["workers"][0]["final"]["oom_kill"] = 1
        self.reject()

    def test_no_budget_event(self):
        self.b["samples"][5]["trace"]["physical"].clear()
        self.reject()

    def test_paid_event_on_control(self):
        self.a["samples"][5]["trace"] = self.b["samples"][5]["trace"]
        self.reject()

    def test_width_event_not_paid(self):
        self.b["samples"][6]["trace"]["physical"] = self.b["samples"][5]["trace"]["physical"]
        self.reject()

    def test_duplicate_root(self):
        events = self.b["samples"][5]["trace"]["physical"]
        events.append(events[0])
        self.reject()

    def test_staged_count(self):
        self.b["samples"][7]["trace"]["physical"][0]["counters"]["staged_rows"] -= 1
        self.reject()

    def test_invisible_work(self):
        c = self.b["samples"][7]["trace"]["physical"][0]["counters"]
        c["work"] = sum(c[k] for k in r.CHAIN[2:])
        self.reject()

    def test_loop_scan(self):
        self.b["samples"][3]["trace"]["physical"][0]["counters"]["loop_examined"] -= 1
        self.reject()

    def test_claimed_traversal(self):
        self.a["samples"][9]["trace"]["batches"][0]["events"] = 1
        self.reject()

    def test_instrumentation_gap(self):
        self.b["samples"][6]["trace"]["error"] = "missing"
        self.reject()

    def test_unexpected_field(self):
        self.http["samples"][4]["extra"] = 123
        self.reject()


if __name__ == "__main__":
    unittest.main()
