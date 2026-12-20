"""Check the published pricing experiment and reject forged comparisons."""
from copy import deepcopy
import gzip
import unittest

import posting_crossover as review
import posting_crossover_evidence as source
from corpus_deferred import RESULTS, encoded, parse

ROOT = RESULTS / "crj-posting-crossover"


class Crossover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = parse(gzip.decompress((ROOT / "ledger.json.gz").read_bytes()))
        cls.report = review.report(cls.receipt)

    def test_all_disjoint_worker_slots_and_typed_bags(self):
        self.assertEqual(encoded(self.report), (ROOT / "report.json").read_bytes())
        self.assertEqual(len(self.report["totals"]), 26)
        self.assertEqual(sum(v["checked"] for v in self.report["totals"].values()), 260)
        for group in self.report["totals"].values():
            self.assertEqual(group["checked_rows"], 732075)
        for model in self.report["models"].values():
            self.assertFalse(any(t["counter_differences"] for t in model["matched_repeats"].values()))
            for pair in ("union/arena", "seal/arena-seal"):
                changes = model["matched_repeats"]["arena1/" + pair]
                self.assertTrue(all(v < 0 for v in changes["peak_delta_bytes"].values()))

    def test_exact_thresholds_and_ties(self):
        for side, aggregate, uniform in [("paired", (549, 8099), (4617, 14213)),
                                         ("meeting", (2164, 40451), (4675, 14137))]:
            for family in ("fixed", "with_balanced"):
                table = self.report["models"][side][family]
                self.assertEqual(table["best_total"]["seal-" + side]["lower"], aggregate)
                self.assertEqual(table["best_total"]["weighted4-" + side]["upper"], aggregate)
                bound = table["best_every_query"]["seal-" + side]
                self.assertEqual(bound["lower"], uniform)
                self.assertEqual(bound["lower_witness"], ["c2rpqs/143", "weighted16-" + side])
                self.assertIsNone(bound["upper"])
                for sample in table["at_price"].values():
                    self.assertEqual(set(sample["ties"]), {"c2rpqs/234"})
                    self.assertEqual(set(sample["ties"]["c2rpqs/234"]), set(table["totals"]))
                    self.assertEqual(sample["best_fixed"], sample["best_per_query"])
        tuning = self.report["models"]["meeting"]["tuning"]["metrics"]
        self.assertEqual(tuning["events"]["nonmonotone"], {"c2rpqs/143": [582592, 551313, 554946]})
        self.assertEqual(len(tuning["items"]["nonmonotone"]), 4)

    def test_replayed_answers_and_receipts(self):
        for field in ("attempts_sha256", "dispatch_sha256"):
            data = deepcopy(self.receipt)
            first = data["runs"]["seal1"]["seal-meeting"]
            first[field] = data["runs"]["seal1"]["seal-paired"][field]
            with self.assertRaisesRegex(ValueError, "reused"):
                review.check(data)
        for change in ("counts", "typed", "worker", "forecast", "missing", "unregistered", "funding"):
            data = deepcopy(self.receipt)
            row = data["runs"]["seal1"]["seal-meeting"]["rows"][-1]
            if change == "counts":
                row["items"] += 1
            elif change == "typed":
                row["typed"][1] = "a" * 64
            elif change == "worker":
                data["binary_sha256"]["seal1"] = source.WORKERS["price1"]
            elif change == "forecast":
                data["runs"]["union1"]["meeting"]["rows"][0]["peak_bytes"] += 1
            elif change == "missing":
                data["runs"]["balance1"]["balanced-meeting"]["rows"].pop()
            elif change == "unregistered":
                row["query"] = "forbidden"
            else:
                data["runs"]["balance1"]["balanced-paired"]["rows"][0]["funded"] = 0
            with self.subTest(change=change), self.assertRaises(ValueError):
                review.check(data)

    def test_redaction_rejects_dropped_fixed_binding_and_inserted_query(self):
        arm = "seal-meeting"
        attempts, records = [], []
        for row in self.receipt["runs"]["seal1"][arm]["rows"]:
            batch = dict(v=1, strategy=arm, eligible=True, reason="eligible", plus=row["id"] != source.ORDER[0],
                         inverse=False, predicate_known=True, fallback=False, pruned_edges=0, gap_hits=0, walk_hits=0,
                         trace_omitted=False, scheduler_ns=0, probe_ns=0, **{k: row[k] for k in source.metrics(arm)})
            record = dict(id=row["id"], status="ok", start=1, ids_ns=2, wall_ns=3, id_rows=row["typed"][0],
                          typed=row["typed"], batches=[batch])
            attempts.append(record)
            records.append(batch)

        def raw(data):
            return b"".join(encoded(x).replace(b"\n", b"") + b"\n" for x in data)

        with self.assertRaisesRegex(ValueError, "fixed endpoint count"):
            source.redact(arm, raw(attempts), raw(records))
        attempts[0]["query"] = "forbidden"
        with self.assertRaisesRegex(ValueError, "record fields"):
            source.redact(arm, raw(attempts), raw(records))


if __name__ == "__main__":
    unittest.main()
