"""In-memory accounting tests, including mutations of the observed records."""

import argparse
from collections import Counter
from fractions import Fraction
from itertools import product
from math import prod
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import evidence
import replay
import tables

SOURCE = ROOT / "source"


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive, cls.results = replay.run(SOURCE)
        cls.data = {k: evidence.table(k) for k in ("calls", "sessions", "receipts", "markers")}

    def check_records(self, **overrides):
        a = self.archive
        data = self.data | overrides
        return evidence.verify_records(a.refs, a.geometry, data["calls"], data["sessions"],
                                       data["receipts"], data["markers"], a.admission)

    def mutate(self, table, index, changes):
        rows = self.data[table].copy()
        rows[index] = rows[index] | changes
        with self.assertRaises(ValueError):
            self.check_records(**{table: rows})

    def test_pins_and_reference_drift(self):
        with self.assertRaises(ValueError):
            evidence.authenticate(SOURCE / "data" / "expected.tsv", "0" * 64)
        with self.assertRaises(ValueError):
            evidence.authenticate(evidence.MEASUREMENTS / "calls.tsv", "0" * 64)
        with self.assertRaises(ValueError):
            replay.verify_results(self.results | {"additional": []})

    def test_reported_estimates_and_sensitivity(self):
        doc = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
        all_ratios = self.results["ratios"]
        for api, sweep in replay.CELLS:
            for group in ("legal", "late"):
                ratios = {r["pair"]: r["gm"] for r in all_ratios
                          if (r["api"], r["sweep"], r["subset"]) == (api, sweep, group)}
                row = [group.title(), tables.label(api, sweep)]
                row.extend(f"{ratios[pair]:.6f}" for pair in replay.PAIRS[:4])
                self.assertEqual(doc.count("| " + " | ".join(row) + " |"), 1)
            sums = Counter()
            for (endpoint, s, b, arm, key), row in self.archive.calls.items():
                if (endpoint, s) == (api, sweep):
                    sums[arm, key.endswith("ok")] += int(row["ns"])
            gain, cost, fraction = tables.budget(self.results["blocks"], api, sweep)
            self.assertEqual(gain, sums["F", True] - sums["X", True])
            self.assertEqual(cost, sums["X", False] - sums["F", False])
            if api == "ids":
                self.assertGreater(gain, 0)
                self.assertEqual(gain * (1 - fraction), fraction * cost)
                self.assertLess(fraction, Fraction(4, 1000))
            else:
                self.assertLess(gain, 0)
                self.assertIsNone(fraction)

    def test_receipt_census_independently(self):
        # A second reader joins just the public receipt dictionary and canonical answers.
        expected = self.archive.refs
        receipts = self.data["receipts"]
        census = Counter()
        totals = Counter()
        for q in self.data["calls"]:
            r, key = receipts[int(q["receipt"])], q["key"]
            self.assertEqual(r["ok"], "1")
            self.assertEqual((r["sha256"], r["size"], r["api"]),
                             (expected[key]["sha256"], expected[key]["body_bytes"], q["api"]))
            transport = (r["native_rows"], r["http"], r["media"])
            if q["api"] == "ids":
                self.assertEqual(transport, (expected[key]["rows"], "", ""))
            else:
                self.assertEqual(transport, ("", "200", "application/sparql-results+json"))
            census[q["phase"], q["api"], q["arm"], q["sweep"], key] += 1
            totals[q["phase"]] += 1
            totals[q["phase"] + "_rows"] += int(expected[key]["rows"])
            totals[q["phase"] + "_bytes"] += int(r["size"])
        self.assertEqual(totals["diagnostic"], 576)
        self.assertEqual(totals["timed"], 2304)
        self.assertEqual(totals["diagnostic_rows"], 140370 * 16)
        self.assertEqual(totals["diagnostic_bytes"], 18386812 * 16)
        self.assertEqual(totals["timed_rows"], 34504704)
        self.assertEqual(totals["timed_bytes"], 4520245248)
        for api, arm, sweep, k in product(("ids", "http"), "FVXS", "01", expected):
            self.assertEqual(census["diagnostic", api, arm, sweep, k], 1)
            self.assertEqual(census["timed", api, arm, sweep, k], 24 if k in evidence.CASES else 0)

    def test_legal_and_late_losses(self):
        actions = self.results["actions"]
        by_pair = Counter((x["pair"], x["subset"]) for x in actions if x["loss"])
        self.assertEqual(by_pair["XV", "legal"], 0)
        self.assertEqual(by_pair["XF", "legal"], 139)
        self.assertEqual(by_pair["XF", "late"], 288)
        directions = list(tables.order_changes(self.results["keys"]))
        self.assertEqual(len(directions), 18)
        self.assertEqual(sum(row[2] == "S/V" for row in directions), 12)

    def test_full_assignment(self):
        for api in evidence.APIS:
            sequences = []
            for b in evidence.BLOCKS:
                lead, order, keys = evidence.layout(b, self.archive.refs)
                if api == "http":
                    order = order[::-1]
                sequences.append((lead, order, keys))
            self.assertEqual(len({(o, k) for _, o, k in sequences}), 24)
            for earlier, later in zip(sequences[::2], sequences[1::2], strict=True):
                lead, arms, keys = earlier
                self.assertEqual(later, (lead, arms[::-1], keys[::-1]))
            for lead in evidence.APIS:
                for field, expected in ((1, 3), (2, 2)):
                    orders = [r[field] for r in sequences if r[0] == lead]
                    self.assertEqual(len(orders), 12)
                    positions = Counter((k, i) for row in orders for i, k in enumerate(row))
                    edges = Counter((x, y) for row in orders for x, y in zip(row, row[1:]))
                    self.assertEqual(set(positions.values()), {expected})
                    self.assertEqual(set(edges.values()), {expected})

    def test_late_swap_preserves_bag_but_fails_order(self):
        calls = self.data["calls"]
        u, v = calls[:2]
        a, b = u["key"], v["key"]
        self.assertEqual((a, b), ("ridgeok", "ridgelate"))
        self.assertEqual(self.archive.geometry[a]["bag_sha256"], self.archive.geometry[b]["bag_sha256"])
        for field in ("rows", "body_bytes"):
            self.assertEqual(self.archive.refs[a][field], self.archive.refs[b][field])
        self.mutate("calls", 0, {"receipt": v["receipt"]})
        self.mutate("calls", 576, {"receipt": v["receipt"]})

    def test_identical_bodies_still_need_assigned_order(self):
        calls = self.data["calls"]
        i = next(i for i, row in enumerate(calls) if row["key"] == "knotlate")
        j = next(i for i, row in enumerate(calls) if row["key"] == "knottwin")
        self.assertEqual(calls[i]["receipt"], calls[j]["receipt"])
        self.mutate("calls", i, {"key": calls[j]["key"]})
        self.mutate("calls", j, {"key": calls[i]["key"]})

    def test_transport_and_size_mutations(self):
        for change in ({"native_rows": "16383"}, {"sha256": "f" * 64}, {"size": "0"},
                       {"ok": "0"}, {"api": "http"}):
            self.mutate("receipts", 0, change)
        http = next(i for i, x in enumerate(self.data["receipts"]) if x["api"] == "http")
        for change in ({"media": ""}, {"http": "206"}, {"native_rows": "0"}):
            self.mutate("receipts", http, change)

    def test_slot_and_duration_mutations(self):
        for change in ({"phase": "diagnostic"}, {"api": "http"}, {"marker": "1"},
                       {"sweep": "1"}, {"arm": "V"}, {"position": "1"},
                       {"ns": "0"}, {"ns": "900"}, {"drop_ns": "-1"}):
            self.mutate("calls", 576, change)
        for change in ({"samples_sha256": "0" * 64}, {"lead": "http"}, {"wall_ns": "0"},
                       {"exit": "1"}, {"peak_bytes": "0"}, {"calls": "11"}):
            self.mutate("sessions", 16, change)
        calls = self.data["calls"]
        for changed in (calls[:575] + calls[576:], calls[:-1], calls + [calls[-1]]):
            with self.assertRaises(ValueError):
                self.check_records(calls=changed)

    def test_diagnostic_mutations(self):
        for change in ({"route": "fallback"}, {"bridge": ""}, {"group": "1,1,1"}):
            self.mutate("markers", 0, change)
        # Two passes also satisfy ridgeok's original per-case expression.
        # The actual stream digest must still reject a change from three to two.
        packed = self.data["markers"][0]["packed"]
        lower = self.data["markers"][0] | {"packed": packed[:-1] + "2"}
        evidence.observed_signature(lower, self.archive.refs["ridgeok"], "F")
        self.mutate("markers", 0, lower)
        self.mutate("markers", 37, {"group": "0,0,0"})
        self.mutate("calls", 0, {"marker": ""})

    def test_primary_integer_certificate(self):
        # Prove the four reported legal means directly from unrounded X and V sums.
        target = {("ids", 0): 61921, ("ids", 1): 53017, ("http", 0): 220977,
                  ("http", 1): 208865}
        sums = Counter()
        for q in self.data["calls"]:
            if q["phase"] == "timed" and q["key"] in ("ridgeok", "foldok", "denseok"):
                sums[q["api"], int(q["sweep"]), int(q["block"]), q["arm"]] += int(q["ns"])
        for (api, sweep), m in target.items():
            a, b = (prod(sums[api, sweep, i, arm] for i in range(24)) for arm in "XV")
            self.assertGreater(a * 2000000**24, b * (2 * m - 1)**24)
            self.assertLess(a * 2000000**24, b * (2 * m + 1)**24)
        for n in (1, 2, 12, 24):
            self.assertEqual(replay.mean([Fraction(2000001, 2000000)] * n), 1.0)
            self.assertEqual(replay.mean([Fraction(2000003, 2000000)] * n), 1.000002)

    def test_every_regression(self):
        tables = self.results
        for all_rows, losses, total, slower in (("actions", "losses", 3456, 2253),
                                                 ("blocks", "block_losses", 1728, 1093)):
            rows = tables[all_rows]
            self.assertEqual(len(rows), total)
            self.assertEqual(sum(r["candidate_ns"] == r["control_ns"] for r in rows), 0)
            expected = [r for r in rows if r["candidate_ns"] > r["control_ns"]]
            self.assertEqual(len(expected), slower)
            self.assertEqual(tables[losses], expected)
            with self.assertRaises(ValueError):
                replay.verify_results(tables | {losses: expected[:-1]})
            wrong = [expected[0] | {"candidate_ns": expected[0]["candidate_ns"] + 1}, *expected[1:]]
            with self.assertRaises(ValueError):
                replay.verify_results(tables | {losses: wrong})

    def test_packed_scatter_confound(self):
        for api, sweep in replay.CELLS:
            for name, n, before in [("ridge", 1024, 3), ("fold", 512, 2), ("dense", 6784, 3)]:
                def observed(arm, suffix):
                    row = self.archive.observed[api, sweep, arm, name + suffix]
                    return tuple(int(x) for x in row["packed"].split(","))
                self.assertEqual((observed("F", "ok")[1], observed("F", "late")[1]), (n, n))
                self.assertEqual((observed("F", "ok")[5], observed("F", "late")[5]), (before, 4))
                self.assertEqual(observed("S", "ok"), observed("V", "ok"))
                self.assertEqual(len({observed(arm, "late") for arm in "XVS"}), 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "source")
    SOURCE = parser.parse_args().source
    unittest.main(argv=[sys.argv[0]], verbosity=2)
