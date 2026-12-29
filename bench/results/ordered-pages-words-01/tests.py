"""In-memory checks of timing, control and caller-visible receipt verification."""

from collections import Counter
from itertools import product
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r.authenticate(False)
        cls.requests = r.read_requests()
        cls.expected, cls.receipts = r.read_answers()

    def test_reported_numbers(self):
        summaries = [x for x in r.table("reference_effects") if x["cohort"] == "all"]
        self.assertEqual(sum(int(s["paired_calls"]) for s in summaries), 256000)
        self.assertEqual(sum(int(s["paired_call_losses"]) for s in summaries), 51250)
        self.assertEqual(sum(int(s["paired_call_ties"]) for s in summaries), 55)
        self.assertEqual(sum(int(s["paired_call_losses"]) for s in summaries
                             if s["xy"].endswith("A")), 211)
        wc = [s for s in summaries if s["xy"] == "WC"]
        self.assertTrue(all(float(s["ea"]) < 1 for s in wc))
        self.assertEqual(sum(int(s["ea_block_losses"]) for s in wc), 13)
        self.assertEqual(sum(int(s["p99_losses"]) for s in wc), 27)
        self.assertEqual(sum(float(s["p99"]) > 1 for s in summaries if s["xy"] == "DC"), 2)
        self.assertEqual(sum(float(s["ea"]) > 1 for s in summaries if s["xy"] == "DW"), 4)
        values = {(s["panel"], s["api"], int(s["sweep"]), s["xy"]): float(s["ea"])
                  for s in summaries}
        readme = (r.ROOT / "README.md").read_text(encoding="utf-8").splitlines()
        for panel, api, sweep in product(r.PANELS, r.APIS, r.SWEEPS):
            place = "Rust" if api == "rust" else "HTTP"
            phase = "first" if sweep == 0 else "repeat"
            row = [panel.title(), place + " " + phase]
            row.extend(f"{values[panel, api, sweep, xy]:.4f}" for xy in r.PAIRS[:4])
            self.assertEqual(readme.count("| " + " | ".join(row) + " |"), 1)
        diag = r.diagnostics(self.requests, self.expected, self.receipts, set())
        for x in diag:
            row = [x["panel"].title()] + [f"{x[k]:,}" for k in (
                "defer", "mapped_bits", "eager_equivalent", "transpose")]
            self.assertEqual(readme.count("| " + " | ".join(row) + " |"), 1)

    def test_population_and_overlap(self):
        by_action = [q for q in self.requests["random"][:160] if q.form == "t"]
        self.assertEqual([q.action for q in by_action if not q.direct], [25])
        full = [int(x["full_rows"]) for x in r.table("requests")
                if x["draw"] == "random1" and x["form"] == "t"]
        self.assertEqual((sum(full), sum(n - 31 for n in full)), (587273, 586033))
        self.assertEqual((len(set(self.expected.values())), len(self.receipts)), (159, 318))
        second = self.requests["random"][160::4]
        overlapping = [32 - abs(a.offset - b.offset) for a, b in zip(by_action, second)]
        shared = [n for n in overlapping if n > 0]
        self.assertEqual((len(shared), sum(shared)), (4, 85))
        deep = self.requests["deep"][::4]
        self.assertEqual([a.action for a, b in zip(second, deep) if a.offset == b.offset], [37])

    def test_order_and_support(self):
        for api in r.APIS:
            sequence = [r.schedule(api, b) for b in r.BLOCKS]
            positions = Counter((m, i) for order in sequence for i, m in enumerate(order))
            edges = Counter((m, n) for order in sequence for m, n in zip(order, order[1:]))
            self.assertEqual((len(positions), set(positions.values())), (25, {2}))
            self.assertEqual((len(edges), set(edges.values())), (20, {2}))
            for even in range(0, 10, 2):
                self.assertEqual(sequence[even], sequence[even + 1][::-1])
        for requests in self.requests.values():
            for even in range(0, 10, 2):
                order = list(r.roster(requests, even))
                self.assertEqual(set(order), set(requests))
                self.assertEqual(order, list(r.roster(requests, even + 1)))

    def test_crossed_receipts_and_visible_answers(self):
        row = next(r.table("timings"))
        first = next(r.roster(self.requests["random"], 0))
        def check_record(value, receipts):
            r.check_group(value, "random", "rust", 0, 0, first, self.expected, receipts, set())
        check_record(row, self.receipts)
        for changed in ({"api": "http"}, {"position": "1"}, {"ordinal": "1"},
                        {"W_receipt": "-1"}, {"C_receipt": "9999"}):
            with self.assertRaises(ValueError):
                check_record(row | changed, self.receipts)
        for replacement in (("http", self.expected["random", first.ordinal]),
                            ("rust", ("0" * 64, "0" * 64))):
            changed = list(self.receipts)
            changed[int(row["D_receipt"])] = replacement
            with self.assertRaises(ValueError):
                check_record(row, changed)
        for field in ("body_sha256", "typed_sha256"):
            changed = list(self.receipts)
            hashes = list(self.expected["random", first.ordinal])
            hashes[int(field == "typed_sha256")] = "0" * 64
            changed[int(row["D_receipt"])] = "rust", tuple(hashes)
            with self.assertRaises(ValueError):
                check_record(row, changed)

    def test_diagnostic_and_clock_mutations(self):
        direct = next(r.table("diagnostics"))
        for change in ({"D_mapped": "32"}, {"W_observed": "defer"},
                       {"S_observed": "ordinary"}, {"D_goal_span": "1"}):
            with patch.object(r, "table", return_value=[direct | change]):
                with self.assertRaises(ValueError):
                    list(r.diagnostics(self.requests, self.expected, self.receipts, set()))
        diag = list(r.table("diagnostics"))
        transposed = next(v for v in diag if v["D_observed"] == "transpose")
        transposed["D_observed"] = "defer"
        with patch.object(r, "table", return_value=diag):
            with self.assertRaises(ValueError):
                list(r.diagnostics(self.requests, self.expected, self.receipts, set()))
        first = next(r.table("timings"))
        for change in ({"A_ns": "0"}, {"S_drop_ns": "-1"}, {"block": "2"}):
            with patch.object(r, "table", return_value=[first | change]):
                with self.assertRaises(ValueError):
                    r.read_samples(self.requests, self.expected, self.receipts, set())

    def test_sham_choices(self):
        # Check the exact envelope with literal enumeration, including ties.
        choices = [(0.8 + i/25, 1.2 - i/25) for i in range(10)]
        theory = r.sham(choices)
        full, balanced, deleted = [], [], []
        for bits in product((0, 1), repeat=10):
            v = [pair[k] for k, pair in zip(bits, choices)]
            full.append(math.prod(v) ** 0.1)
            if sum(bits) == 5:
                balanced.append(full[-1])
            for j in range(5):
                deleted.append(math.prod(x for i, x in enumerate(v) if i//2 != j) ** 0.125)
        self.assertEqual((len(full), len(balanced)), (1024, 252))
        for label, observed in [("any_min", min(full)), ("any_max", max(full)),
                                ("balanced_min", min(balanced)), ("balanced_max", max(balanced)),
                                ("min_after_deleting_mirror", min(deleted)),
                                ("max_after_deleting_mirror", max(deleted))]:
            self.assertAlmostEqual(theory[label], observed)

    def test_weighting_and_nearest_rank(self):
        self.assertEqual(r.quantiles(range(1, 101)), [50, 95, 99])
        self.assertEqual(r.quantiles(range(1, 9)), [4, 8, 8])
        ea, suite = r.estimates({0: (1, 2), 1: (120, 100)})
        self.assertLess(ea, 1)
        self.assertGreater(suite, 1)

    def test_regression_seal(self):
        sample = dict(block=2, position=3, ordinal=50, x_ns=45, y_ns=34, extra_ns=11)
        expected = r.digest(b"2\t3\t50\t45\t34\t11\n")
        self.assertEqual(r.loss_commitment([sample])["sha256"], expected)
        changed = sample | dict(ordinal=51)
        self.assertNotEqual(r.loss_commitment([changed])["sha256"], expected)
        self.assertEqual(r.loss_commitment([])["sha256"], r.digest(b""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
