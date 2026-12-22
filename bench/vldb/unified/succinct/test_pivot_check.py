"""Independent byte bounds, exact pivot pricing and negative controls."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from pivot_check import OUT, audit, census, fixture, price, vector
from stream_census import census as wd, bound


class Pivot(unittest.TestCase):
    def test_supported_wd_envelope(self):
        dimensions, build = wd()
        _, _, p, _, m = dimensions
        base = bound(*dimensions)
        maps_and_y = base["image_bytes"]-base["sp_bytes"]
        k = 1 << ((p-1).bit_length()-1)
        disjoint = min(i//(2*(i-k)) for i in range(k+1, p+1))
        self.assertEqual(disjoint, 10)
        support = 16 + 14*vector(m, True) + vector(m//disjoint)
        self.assertEqual(support, 1_500_993_520)
        folded = maps_and_y+support
        self.assertEqual(folded, 8_717_405_360)
        files = build["files_bytes"]
        self.assertEqual(folded + files["dictionary.unified"] + files["MANIFEST"], 11_803_582_782)

    def test_group_degree_is_distinct_from_edge_degree(self):
        rows = fixture("multiplicity", None)
        _, hist = census(rows)
        groups = price(hist, "support", "adaptive")
        edge_counts = [sum(1 for _, p, _ in rows if p == i) for i in range(5)]
        edges = price(edge_counts, "support", "adaptive")
        self.assertEqual(groups["pivot"], 2)
        self.assertNotEqual(groups["pivot"], edges["pivot"])
        self.assertEqual(groups["active"], 1640)

    def test_no_gain_no_image_and_positive_minimum(self):
        for p in (1, 2, 4, 128, 2048):
            self.assertEqual(price([290]*p,"support","adaptive")["saving"], 0)
        hist = [271, 110, 340, 91, 390, 74, 350, 330, 342, 346, 71]
        result = price(hist, "support", "adaptive")
        expected = min((sum(hist[t:t+6]), t) for t in range(6))
        self.assertEqual((result["active"], result["pivot"]), expected)
        self.assertEqual(result["saving"], -sum(result["delta"]))

    def test_a_high_occupancy_fold_can_raise_full_scan_reads(self):
        with redirect_stdout(io.StringIO()):
            _, ledger = audit("flat-three", OUT, None)
        (base, normal), (new, clipped) = [ledger["support", arm] for arm in ("off", "adaptive")]
        self.assertLess(new["length"], base["length"])
        for order in ("spo", "pso"):
            key = order, None, base["build"]["distinct"], "seeded", "refund"
            self.assertGreater(clipped[key]["read_bytes"], normal[key]["read_bytes"])

    def test_unbacked_reuse_shifted_cut_and_failed_receipts_are_rejected(self):
        graph = "flat-three"
        lines = (OUT/f"{graph}.jsonl").read_text().splitlines()
        slot = next(i for i, line in enumerate(lines)
                    if '"mode":"first"' in line and '"rank":"off"' in line)
        item = json.loads(lines[slot])
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/f"{graph}.jsonl"
            for changed in [dict(item, reuse=["off","off"]), dict(item, reconstructed="0"*64),
                            dict(item, spec=dict(item["spec"], start=item["spec"]["start"]+1)),
                            dict(item, build=dict(item["build"], framing=0))]:
                trial = lines.copy()
                trial[slot] = json.dumps(changed)
                target.write_text("\n".join(trial)+"\n")
                with self.assertRaises(ValueError):
                    audit(graph, target.parent, None)


if __name__ == "__main__":
    unittest.main()
