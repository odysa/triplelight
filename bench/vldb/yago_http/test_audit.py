"""Check losses, failed windows, and replay rejection without requiring an RDF engine."""

from copy import deepcopy
import json
import unittest

from analyze import analyze, contrast, failure, service
from audit import audit, response, unpack
from protocol import PUBLISHED
from http_sensitivity import analyze as sensitivity


class Statistics(unittest.TestCase):
    def test_nearest_rank(self):
        values = service([dict(ns=i) for i in range(1, 101)])
        self.assertEqual([values[f"p{k}_ns"] for k in (50, 95, 99)], [50, 95, 99])
        self.assertEqual(values["total_ns"], 5050)
        self.assertIsNone(service([]))

    def test_losses_and_completions_are_distinct(self):
        specs = {k: dict(family="path") for k in "abc"}
        pair = contrast({"a": 10, "b": 20, "c": 3}, {"a": 20, "b": 10, "d": 2}, specs)
        self.assertEqual(pair["left_only"], ["c"])
        self.assertEqual(pair["right_only"], ["d"])
        self.assertEqual(pair["ratios"], {"a": .5, "b": 2})
        self.assertEqual(pair["matched"], dict(n=2, gains=1, losses=1, ties=0, gmean=1., by_total=1.))
        self.assertIsNone(contrast({"a": 1}, {"b": 1}, specs)["matched"])

    def test_timeout_inside_json(self):
        row = dict(status="invalid_answer", code=200, wire_sha256="payload")
        body = "Query cancelled due to timeout during execution\nIncomplete results"
        self.assertEqual(failure(row, {"payload": body}), "truncated_timeout")
        self.assertEqual(failure(row, {"payload": ""}), "invalid_answer")


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = unpack(PUBLISHED / "ledger.json.gz")
        cls.rows = cls.data["events"]

    def test_all_slots_and_failures(self):
        report = analyze(self.data)
        self.assertEqual(sum(report["states"].values()), 7464)
        self.assertEqual(report, json.loads((PUBLISHED / "summary.json").read_bytes()))

    def test_post_hoc_servers_and_body_coverage(self):
        data = unpack(PUBLISHED / "sensitivity.json.gz")
        report = sensitivity(data)
        self.assertEqual(report["states"], {"ok": 3440})
        self.assertTrue(report["same_boot"] and report["same_binary"])
        self.assertEqual(report, json.loads((PUBLISHED / "sensitivity.json").read_bytes()))
        data["events"][2]["arm"] = "auto"
        with self.assertRaises(ValueError):
            sensitivity(data)

    def test_changed_window(self):
        rows = self.rows[:]
        i = next(i for i, row in enumerate(rows) if row["event"] == "finish")
        rows[i] = deepcopy(rows[i])
        rows[i]["windows_ns"]["first"] = 0
        with self.assertRaises(ValueError):
            audit(dict(self.data, events=rows))

    def test_lost_slot(self):
        with self.assertRaises(ValueError):
            audit(dict(self.data, events=self.rows[:4] + self.rows[5:]))

    def test_forged_completion(self):
        row = next(r for r in self.rows if r.get("status") == "http_error")
        with self.assertRaises(ValueError):
            response(dict(row, status="ok"), {}, self.data["bodies"], {})

    def test_shifted_body_or_count(self):
        row = next(r for r in self.rows if r.get("status") == "ok")
        with self.assertRaises(ValueError):
            response(row, {}, {row["wire_sha256"]: "{}"}, {})
        with self.assertRaises(ValueError):
            response(dict(row, typed=[10, row["typed"][1]]), dict(scalar=False, label=row["label"], typed=row["typed"]),
                     self.data["bodies"], {})


if __name__ == "__main__":
    unittest.main()
