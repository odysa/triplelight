"""Recheck the seeded source, prefix coverage, scale measurements and controls."""
from io import BytesIO
import json
from pathlib import Path
import random
import unittest

import page_check
import scale_panel
import seeded

ROOT = Path(__file__).resolve().parent / "evidence"


class Scale(unittest.TestCase):
    def test_seeded_input_strictness_and_reproducibility(self):
        for n in [0,1,399,401]:
            with self.assertRaises(ValueError):
                seeded.subjects(n)
        out = BytesIO()
        receipt = seeded.generate(out,40000)
        self.assertEqual(receipt["dump_sha256"],
                         "96666e1a9435f5ee9bbd6dc10236c8d210cc10b01c6b19632139bfa5789c49a9")
        rows = list(page_check.TRIPLE.iter_unpack(out.getvalue()))
        self.assertEqual(rows,sorted(set(rows)))
        self.assertEqual(len(rows),40000)
        self.assertEqual(len({p for _,p,_ in rows[:20000]}),8)
        self.assertEqual(len({p for _,p,_ in rows[20000:]}),128)
        for s in range(2000):
            group = rows[20*s:20*(s+1)]
            self.assertEqual(group,seeded.group(s,2000,seeded.SEED))
            self.assertEqual({(o-1)%20 for _,_,o in group},set(range(20)))

    def test_point_and_pair_bounds_with_ties(self):
        rng = random.Random(65)
        for fixed in range(3):
            rows = []
            for i in range(12289):
                row = [i,i,i]
                row[fixed] = 0
                row[(fixed+1)%3] = rng.randrange(15)
                rows.append(tuple(row))
            raw = b"".join(page_check.TRIPLE.pack(*row) for row in sorted(rows))
            sample = [(s,p,o,o+1) for s,p,o in rng.sample(rows,6)]
            for mode in ("auto","online","monge","rolling","elastic","dynamic","overlap","sliding"):
                cuts = dict(epochs=0,windows=0,largest=0,groups=0,mixed=0,extra=0,fallback=0,ops_rows=0)
                leaves = []
                for strip in page_check.adaptive(BytesIO(raw),len(rows),3,mode,cuts):
                    axes = list(zip(*strip))
                    descriptor = page_check.Descriptor(1,tuple(map(min,axes)),tuple(map(max,axes)))
                    leaves.append((len(strip),descriptor))
                u,g,f,c = [cuts[key] for key in ("largest","groups","windows","extra")]
                for p in scale_panel.forecasts(leaves,sample):
                    if p["kind"] in ["hit","miss","unit"]:
                        self.assertLessEqual(p["nodes"][0],41)
                        self.assertLessEqual(max(p["nodes"][1:]),83)
                    if p["kind"] != "pair":
                        continue
                    a,b = [(0,1),(0,2),(1,0),(1,2),(2,0),(2,1)][p["order"]]
                    t = sample[p["sample"]]
                    exact = sum(row[a]==t[a] and row[b]==t[b] for row in rows)
                    overhead = {1:4*u,2:2*u+2*g+c,3:10*f}[a+b]
                    self.assertLessEqual(p["nodes"][0],overhead + (exact+2)//3)

    def test_matched_fragment_archive_against_original_10m(self):
        path=ROOT/"scale-v32-10m.jsonl"
        ref=ROOT/"scale-v17-10m.jsonl"
        head,*rows,tail=map(json.loads,path.read_text().splitlines())
        runs=list(scale_panel.replay(path,ref))
        self.assertEqual(head["revision"],"d6066d22cd589bedf05e1a8e4e87a7cbde4ee982")
        self.assertEqual(head["manifest"]["rows"],10_000_000)
        self.assertEqual([d["layout"] for d in runs],list(scale_panel.SCHEDULES[scale_panel.FRAGMENTS]))
        self.assertEqual(sum(d["task"]=="scan" for d in rows),36)
        self.assertEqual(sum(len(d["events"]) for d in rows if d["task"]=="peek"),720)
        self.assertEqual(tail["peak_named_bytes"],max(x["bytes"] for x in runs)+32*len(head["trace"]))
        for d in rows:
            if d["task"]=="scan":
                e,=d["events"]
                self.assertEqual(e["file_reads"],39686)
                self.assertEqual(e["file_bytes"],e["file_read_bytes"])
                self.assertEqual(e["reopened"],0)
            if d["task"]=="peek":
                for e in d["events"]:
                    if e["kind"] in ("hit","miss","unit"):
                        self.assertLessEqual(e["leaves"],41)
        by_arm={d["layout"]:d for d in runs}
        for base,first,last in [("auto","monge","elastic"),("online","rolling","dynamic")]:
            control=by_arm[base]
            for arm in (first,last):
                other=by_arm[arm]
                self.assertEqual(control["framing"]-other["framing"],52*(control["parts"]-other["parts"]))
        observed={row["layout"]:[] for row in rows if row.get("task")=="build"}
        for r in rows:
            if r["task"]=="scan":
                observed[r["layout"]].append(r["events"][0]["peak_queue_bytes"])
        for old,new in (("auto","elastic"),("online","dynamic")):
            self.assertGreater(max(observed[new]),max(observed[old]))
            self.assertLess(by_arm[new]["bytes"],by_arm[old]["bytes"])
        self.assertEqual(by_arm["auto"]["max_queue"],by_arm["elastic"]["max_queue"])
        self.assertGreater(by_arm["dynamic"]["max_queue"],by_arm["online"]["max_queue"])
        self.assertGreater(by_arm["elastic"]["prefix_bytes"]["pair"],
                           by_arm["auto"]["prefix_bytes"]["pair"])

    def test_complete_scale_run(self):
        path = ROOT / "scale-v17-10m.jsonl"
        head,*records,tail = map(json.loads,path.read_text().splitlines())
        self.assertEqual(head["manifest"]["dump_sha256"],
                         "6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d")
        self.assertEqual(head["manifest"]["rows"],10_000_000)
        self.assertEqual(tail["dump_sha256"],head["manifest"]["dump_sha256"])
        runs = {r["layout"]:r for r in scale_panel.replay(path)}
        self.assertEqual(set(runs),set(scale_panel.LAYOUTS))
        self.assertEqual(sum(row["task"]=="scan" for row in records),24)
        self.assertEqual(sum(len(row["events"]) for row in records if row["task"]=="peek"),480)
        for row in records:
            if row["task"]=="scan":
                e, = row["events"]
                self.assertEqual(e["file_reads"],39686)
                self.assertEqual(e["file_bytes"],e["file_read_bytes"])
            if row["task"]=="peek":
                for e in row["events"]:
                    if e["kind"] in ["hit","miss","unit"]:
                        self.assertLessEqual(e["leaves"],41)


if __name__ == "__main__":
    unittest.main()
