"""Cross-check the published anonymous projections and historical assignments."""

import unittest

from . import capture, review
from ..output_limits import costs
from audit_pack import parse
from prepare import digest


class Observations(unittest.TestCase):
    def test_graph_and_assignment_pin(self):
        raw = (capture.OUT / "capture.json").read_bytes()
        self.assertEqual(digest(raw), "b255abf2d097a0c10a2a94b1b3285dbcf2480aa6664a9df7144d1ca1ef14b2d0")
        report = parse((capture.OUT / "report.json").read_bytes())
        self.assertEqual(parse(raw), report["capture"])
        result = report["capture"]
        self.assertEqual(result["plan"], capture.REGISTERED)
        plan = parse(capture.PLAN.read_bytes())
        for statistic, planned in (("checked", "controls"), ("measurements", "probes"), ("assignments", "admitted")):
            self.assertEqual(result[statistic], plan["packet"][planned])
        for key in ("triples", "subjects"):
            self.assertEqual(result["graph"][key], plan["graph"]["expected_" + key])
        self.assertEqual(report["union"]["agreement"]["conflicts"], {})
        self.assertEqual(report["union"]["corpus"]["assigned"], 2658)
        self.assertEqual(report["union"]["row_limit"], costs.ROWS)
        for item in report["union"]["attempts"].values():
            self.assertEqual(item["assigned"], 2658)
            self.assertEqual(item["disputes"], {})

    def test_interval_partition(self):
        history = (capture.OUT / "history.json").read_bytes()
        self.assertEqual(digest(history), review.HISTORY)
        report = parse((capture.OUT / "report.json").read_bytes())
        records = report["stages"]
        for k in ("focus", "other", "all"):
            data = records[k]
            count = parse(history)[k]["count"]
            self.assertEqual(data["assigned"], count)
            self.assertEqual(data["membership"], parse(history)[k]["membership"])
            base, low, types = data["baseline"], data["wildcard"], data["intervals"]
            self.assertEqual(base["checked"], count)
            self.assertEqual(low["checked"], count)
            for field in ("row_cap", "delivery", "rows", "json_bytes", "buffer_bytes"):
                self.assertLessEqual(base[field], low[field])
            self.assertEqual(low["row_cap"] - base["row_cap"], types.get("crossed", 0))
            self.assertEqual(low["row_cap"] + types.get("within_rows", 0) + types.get("straddles", 0), count)
            self.assertLessEqual(types.get("empty", 0), types.get("exact", 0))
        for group in ("baseline", "wildcard", "intervals"):
            keys = set().union(*(r[group] for r in records.values()))
            for field in keys:
                self.assertEqual(sum(records[k][group].get(field, 0) for k in ("focus", "other")),
                                 records["all"][group].get(field, 0))
