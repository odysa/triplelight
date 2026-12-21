"""Check the published component sums without private graph or launch files."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .role_components import ARMS, GROUPS, IMAGES, TERMS, read, requests, total


RECEIPT = Path(__file__).resolve().parents[2] / "bench/results/unified-hybrid/component-check.json"


class Components(unittest.TestCase):
    def test_receipt(self):
        data = read(RECEIPT)
        for graph, counts in [
            ("compact", (299694, 9270738, 3686851, 90523, 192)),
            ("expanded", (1001790, 26520489, 11682048, -339432, 118)),
        ]:
            rows, native, packed, delta, extended = counts
            panel = data["yago"][graph]
            self.assertEqual(panel["triples"], rows)
            self.assertEqual(panel["rows"]["bytes"], 24 * rows)
            self.assertEqual(panel["baseline_bytes"], native)
            self.assertEqual(total(panel["native"]), native)
            terms = sum(panel["native"][k]["bytes"] for k in TERMS)
            for arm in IMAGES:
                image = panel["images"][arm]
                self.assertEqual(image["bytes"], image["parts"]["total"])
                self.assertEqual(terms + image["bytes"], panel["with_native_terms"][arm])
            role = panel["images"]["G-role-span"]
            self.assertEqual(total(panel["packed_terms"]) + role["bytes"], packed)
            self.assertEqual(panel["packed_role_total"], packed)
            self.assertEqual(panel["bytes_over_12"], delta)
            self.assertEqual(packed - 12 * rows, delta)
            for batch, n in (("primary", 38), ("extended", extended)):
                campaign = panel["campaigns"][batch]
                self.assertEqual(campaign["cases"], n)
                for arm in ARMS:
                    outcomes = campaign["arms"][arm]
                    failures = 4 * int(batch == "primary" or graph == "compact")
                    self.assertEqual(outcomes.get("memory_limit", 0), failures)
                    self.assertEqual(outcomes["ok"], 4 * n - failures)
            build = data["builds"][graph]
            self.assertEqual(build["rows"], panel["rows"])
            self.assertEqual(build["image"]["sha256"], role["sha256"])
        for graph in data["builds"].values():
            values = graph["max_rss_bytes"]
            self.assertEqual(set(values), set(GROUPS))
            for peaks in values.values():
                self.assertEqual(len(peaks), 2)
                self.assertGreater(min(peaks), 0)
        peaks = data["builds"]["skew"]["max_rss_bytes"]
        self.assertEqual(peaks["reference"], [1089601536, 1087881216])
        observed = [n for k in GROUPS[1:] for n in peaks[k]]
        self.assertEqual((min(observed), max(observed)), (486998016, 488341504))

    def test_incomplete_is_never_an_answer(self):
        case = dict(label="typed-targets", typed=[2, "a"])
        valid = dict(label=case["label"], status="ok", slot=0, answer=case["typed"])
        refusal = dict(label=case["label"], status="memory_limit", slot=0)
        with TemporaryDirectory() as d:
            log = Path(d) / "request.jsonl"

            def attempt(row):
                log.write_text(json.dumps(row))
                return requests(log, [case])

            self.assertEqual(attempt(valid), {"ok": 1})
            self.assertEqual(attempt(refusal), {"memory_limit": 1})
            for wrong in (dict(valid, answer=[1, "a"]), dict(valid, slot=2),
                          dict(refusal, status="timeout"), dict(refusal, answer=case["typed"])):
                with self.assertRaises(ValueError):
                    attempt(wrong)


if __name__ == "__main__":
    unittest.main()
