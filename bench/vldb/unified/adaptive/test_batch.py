"""Recheck each batched request and its shared physical cover."""
from pathlib import Path
import unittest

import batch_panel
import signature_model

ROOT = Path(__file__).resolve().parent / "evidence"


class Batch(unittest.TestCase):
    def test_shared_axis_lookups_keep_the_local_bound_for_both_schedules(self):
        for mode in ("auto","online"):
            rows = list(batch_panel.replay(ROOT / ("axis-"+mode+"-v24.jsonl")))
            self.assertEqual(len(rows),21)
            self.assertEqual(sum(r["queries"] for r in rows),378)
            for old,shared,hybrid in zip(*(rows[i::3] for i in range(3)),strict=True):
                for result in (shared,hybrid):
                    savings = result["axis_floor"]-result["axis_charge"]-result["leaf_charge"]
                    self.assertGreaterEqual(savings,0)
                    self.assertLessEqual(result["local_read_bytes"]+savings,old["local_read_bytes"])
                if old["case"]=="citations":
                    self.assertGreater(hybrid["buffered"],shared["buffered"])
                    self.assertGreater(hybrid["replacements"],0)

    def test_sweep_bounds_and_rejected_opportunities(self):
        rows = list(batch_panel.replay(ROOT / "sweep-v23.jsonl"))
        self.assertEqual(len(rows),28)
        for direct,sweep,proof,admit in zip(*(rows[i::4] for i in range(4)),strict=True):
            self.assertEqual(proof["measured"]-admit["measured"],
                             direct["local_read_bytes"]-admit["local_read_bytes"])
            self.assertLessEqual(admit["local_read_bytes"],direct["local_read_bytes"])
            if admit["case"]=="citations":
                self.assertEqual((admit["considered"],admit["qualified"]),(1263,0))
                self.assertLess(sweep["local_read_bytes"],direct["local_read_bytes"])
            if admit["case"]=="ontology":
                self.assertGreater(sweep["local_read_bytes"],direct["local_read_bytes"])
            if admit["case"]=="complete":
                self.assertEqual(admit["qualified"],128)
                self.assertEqual((proof["measured"],admit["measured"]),(624896,15104))

    def test_plane_model_and_sparse_losses(self):
        rows = list(batch_panel.replay(ROOT / "planes-v22.jsonl"))
        self.assertEqual(len(rows),28)
        for direct,cut,ranks,planes in zip(*(rows[i::4] for i in range(4)),strict=True):
            self.assertEqual(len({r["bytes"] for r in (direct,cut,ranks,planes)}),1)
            self.assertEqual(len({r["witnesses"] for r in (direct,cut,ranks,planes)}),1)
            self.assertLessEqual(planes["planes"],planes["budget"])
            if planes["case"]=="fan":
                self.assertEqual((planes["planes"],planes["budget"]),(297,745))
                self.assertLess(planes["local_read_bytes"],ranks["local_read_bytes"])
                self.assertGreater(planes["route_writes"],ranks["route_writes"])
            if planes["case"] in ("citations","seeded","ontology"):
                self.assertGreater(planes["local_read_bytes"],direct["local_read_bytes"])

    def test_dual_charges_cover_every_owner_activation(self):
        groups = [tuple(i for i in range(3) if mask >> i & 1) for mask in range(1,8)]
        for bits in range(128):
            demand = {g:2+j%5 for j,g in enumerate(groups) if bits >> j & 1}
            fees = [3,5,8]
            target = min(sum(fees[i] for i in active) +
                         sum(value for g,value in demand.items() if not set(g)<=active)
                         for active in map(set,[(),*groups]))
            self.assertEqual(signature_model.packing(demand,fees.copy()),target)

    def test_overlaps_preserve_the_option_to_mix(self):
        tasks = [([*range(64),64+i//2,96+i],[y for y in range(16) if (y+i)%3])
                 for i in range(8)]
        direct,share,cut = signature_model.objective(tasks)
        self.assertLess(cut,min(direct,share))

    def test_cut_certificates_and_counterexamples(self):
        rows = list(batch_panel.replay(ROOT / "signatures-v21.jsonl"))
        self.assertEqual(len(rows),21)
        self.assertEqual(sum(r["queries"] for r in rows),378)
        for direct,share,cut in zip(rows[::3],rows[1::3],rows[2::3],strict=True):
            self.assertLessEqual(cut["price"],min(share["price"],direct["price"]))
            self.assertEqual(cut["bytes"],direct["bytes"])
            self.assertEqual(cut["bytes"],share["bytes"])
            if cut["case"]=="fan":
                self.assertLess(cut["price"],share["price"])
                self.assertGreater(cut["local_read_bytes"],share["local_read_bytes"])
            if cut["case"]=="patch":
                self.assertEqual((cut["price"],cut["mixed"],cut["witnesses"]),(283,2,702))
            if cut["case"]=="citations":
                self.assertEqual(cut["shared_classes"],0)
                self.assertGreater(cut["vertices"],0)

    def test_joint_covers_and_cross_query_witnesses(self):
        records = list(batch_panel.replay(ROOT / "shared-v20.jsonl"))
        self.assertEqual(len(records),18)
        self.assertEqual(sum(r["queries"] for r in records),354)
        for single,pages,stars in zip(records[::3],records[1::3],records[2::3],strict=True):
            self.assertEqual(single["witnesses"],pages["witnesses"])
            self.assertEqual(single["witnesses"],stars["witnesses"])
            self.assertEqual(pages["bytes"],stars["bytes"])
            self.assertLessEqual(pages["bytes"],single["bytes"])
            self.assertLessEqual(stars["saved_bytes"],pages["saved_bytes"])
            if stars["case"]=="fan":
                self.assertEqual((single["bytes"],stars["bytes"]),(1718956,41728))
                self.assertEqual(stars["projected"],2816)
                self.assertEqual(stars["witnesses"],241292)
            if stars["case"]=="complete":
                self.assertEqual(stars["cross_hits"],1024)
            if stars["case"]=="citations":
                self.assertEqual(stars["cross_hits"],0)


if __name__ == "__main__":
    unittest.main()
