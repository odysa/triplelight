"""Holdout integrity checks with no dependency on private graph or frame files."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import wd_holdout as wd


class Journal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = wd.evidence(wd.ROOT)
        cls.report = wd.verify(wd.ROOT)

    def test_frozen_summary(self):
        self.assertEqual(wd.digest((wd.ROOT/"summary.json").read_bytes()),
                         "814a5316e026fcc37e06c28f59984a35b81bb7361ea7dc606bc516290acb2c1d")
        audit = self.report["work"]
        self.assertEqual((audit["rows"], audit["blocks"], audit["stage"], audit["spills"]),
                         (1_253_567_798, 4_896_750, 0, 0))
        self.assertLess(audit["fixed"], audit["budget"])
        self.assertGreater(self.report["capacity"]["legacy"], audit["budget"])
        self.assertEqual(self.data["replica"]["verified_lines"], 73)

    def test_layout_vetoes(self):
        rows = self.report["layout"]["placements"]
        self.assertEqual({k for k, r in rows.items() if not r["scatter_admit"]}, {"heavy", "highcall"})
        self.assertEqual({k for k, r in rows.items() if r["extra_bytes"] < 0}, {"heavy", "transfer"})
        self.assertEqual((rows["unpriced"]["saved"], rows["unpriced"]["extra_bytes"]),
                         (1_462_377_987, 87_466_444_676))
        self.assertTrue(all(r["extra_calls"] > 0 and r["ordered_admit"] for r in rows.values()))
        for name, row in rows.items():
            q, call = wd.SCENARIOS[name]
            self.assertEqual(row["score_gap"], row["primary_gap"]*q*call)

    def test_all_writer_and_dual_comparisons(self):
        schedules = self.report["forecast"]
        self.assertEqual(len(schedules), 7)
        for row in schedules.values():
            bound = row["page_bounds"]
            self.assertGreater(bound["staged"][1], max(*bound["direct"], bound["bytes"],
                                                        bound["staged"][0], bound["staged"][2]))
            control = row["policies"]
            self.assertEqual(len(control), 12)
            self.assertTrue(all(x[0] >= row["staged_lower"] for x in control.values()))
            self.assertGreater(control["size0"][1], row["equal_calls"])
            self.assertLess(control["two1"][1], row["equal_calls"])
            self.assertEqual(min(x[1] for x in control.values()), control["step1"][1])
        light = schedules["light"]["policies"]
        self.assertEqual(light["two1"][1]-light["two0"][1], 171)

    def test_reject_different_source_and_standalone(self):
        for item, key in (("source", "graph"), ("replica", "verified_lines"), ("frames", "masks")):
            data = deepcopy(self.data)
            data[item][key] = None
            with self.assertRaises(ValueError):
                wd.summarize(data)

    def test_reject_inconsistent_worker_outputs(self):
        for worker in wd.WORKERS:
            data = deepcopy(self.data)
            data[worker]["raw"] += "\nextra"
            with self.assertRaises(ValueError):
                wd.summarize(data)
        data = deepcopy(self.data)
        data["price"]["host"]["path"] = "unexpected"
        with self.assertRaises(ValueError):
            wd.summarize(data)

    def test_reject_altered_ledger(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"holdout.json.gz"
            for raw in (b"{}", b" " * ((1 << 20)+1)):
                path.write_bytes(gzip.compress(raw))
                with self.assertRaises(ValueError):
                    wd.evidence(path.parent)

    def test_compare_rebuilt_workers(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (*wd.INPUTS, *wd.WORKERS):
                row = deepcopy(self.data[name])
                if name in wd.WORKERS:
                    row["wall_ns"] += 11
                if name in {"departure", "price"}:
                    row["prior_sha256"] = wd.digest((root/"writer.json").read_bytes())
                if name == "support":
                    row["prices_sha256"] = wd.digest((root/"price.json").read_bytes())
                (root/(name+".json")).write_bytes(wd.wire(row))
            wd.compare_new(self.data, root)
            (root/"writer.json").write_bytes(wd.wire(self.data["writer"]))
            with self.assertRaisesRegex(ValueError, "dependency"):
                wd.compare_new(self.data, root)
            row = deepcopy(self.data["writer"])
            row["raw"] += "extra"
            (root/"writer.json").write_bytes(wd.wire(row))
            with self.assertRaisesRegex(ValueError, "counters"):
                wd.compare_new(self.data, root)


if __name__ == "__main__":
    unittest.main()
