"""Independent byte optimum, query replay and negative controls."""
from functools import lru_cache
from pathlib import Path
import random
import unittest

import axis_check
import axis_panel

ROOT=Path(__file__).resolve().parent/"evidence"


class Axis(unittest.TestCase):
    def test_width_against_all_codes(self):
        for q in [1,2,3,64,127,4095,65535]:
            for width in range(64):
                for excess in [-1,0,1]:
                    gap=(q<<width)+excess
                    price=min(q*(1+b)+(gap>>b) for b in range(65))
                    self.assertEqual(axis_check.cost(q,gap),12+(price+7)//8)

    def test_owner_choices_against_explicit_incidences(self):
        rng=random.Random(9876)
        for n in range(1,11):
            rows=[]
            stats=[]
            for i in range(n):
                if i==6:
                    rows.append(None)
                    stats.append(None)
                    continue
                row={side:sorted(rng.sample(range(10_000),rng.randrange(20,44))) for side in (0,2)}
                stats.append({side:(ids[0],ids[-1],len(ids),len(axis_check.words(ids))-13)
                              for side,ids in row.items()})
                rows.append(row)
            for h in (0,1,2,4,64):
                @lru_cache(None)
                def best(i):
                    if i==n:
                        return 0
                    maximum=best(i+1)
                    for j in range(i+1,min(n,i+h)+1):
                        if rows[j-1] is None:
                            break
                        for axis in (0,2):
                            occurrences=sorted((v,k) for k,r in enumerate(rows[i:j]) for v in r[axis])
                            base=occurrences[0][0]
                            residuals=[(v-base)*(j-i)+owner-pos
                                       for pos,(v,owner) in enumerate(occurrences)]
                            direct=sum(len(axis_check.words(r[axis]))-13 for r in rows[i:j])
                            maximum=max(maximum,best(j)+direct-
                                        axis_check.cost(len(occurrences),max(residuals)))
                    return maximum
                self.assertEqual(axis_check.savings(stats,h),best(0))

    def test_physical_archives_and_asymmetric_costs(self):
        seen=0
        for width,cases in [(128,["real","thin","skew","cube","wide","braid"]),
                            (256,["real","skew","braid"])]:
            for tag in cases:
                rows=list(axis_panel.replay(ROOT/f"axes-{tag}-{width}-v34.jsonl"))
                for case in {r["case"] for r in rows}:
                    runs={r["layout"]:r for r in rows if r["case"]==case}
                    self.assertEqual(set(runs),set(axis_panel.LAYOUTS))
                    seen+=len(runs)
                    for arm in ("solo","pooled","streamed"):
                        base=runs[axis_panel.LAYOUTS[arm][0]]
                        self.assertLessEqual(runs[arm]["bytes"],base["bytes"])
                        self.assertEqual(runs[arm]["queued"],base["queued"])
                    self.assertLessEqual(runs["pooled"]["bytes"],runs["solo"]["bytes"])
                    if width==128 and case in ("ontology","citations","skew"):
                        base,merged=runs["auto"],runs["pooled"]
                        self.assertLess(merged["sp_bytes"],base["sp_bytes"])
                        self.assertGreater(merged["po_bytes"],base["po_bytes"])
                        self.assertGreater(merged["peak"],base["peak"])
                        self.assertLess(merged["sp_seeks"],runs["solo"]["sp_seeks"])
        self.assertEqual(seen,55)

    def test_deferred_prices_and_retained_charges(self):
        seen=0
        for width,cases in [(128,["real","thin","skew","cube","wide","braid"]),
                            (256,["real","skew","braid"])]:
            for tag in cases:
                rows=list(axis_panel.replay(ROOT/f"axes-{tag}-{width}-v35.jsonl"))
                for case in {r["case"] for r in rows}:
                    runs={r["layout"]:r for r in rows if r["case"]==case}
                    self.assertEqual(set(runs),set(axis_panel.LATE))
                    seen+=len(runs)
                    a=runs["auto"]
                    self.assertEqual(runs["late"]["bytes"],runs["pooled"]["bytes"])
                    self.assertLessEqual(runs["strict"]["bytes"],runs["solo"]["bytes"])
                    for arm in ("strict","priced"):
                        for prefix in ("sp","po","so","hit"):
                            mode=runs[arm]
                            cost=axis_panel.FEES[arm]
                            x,y=prefix+"_bytes",prefix+"_seeks"
                            self.assertLessEqual(mode[x]+cost*mode[y],a[x]+cost*a[y])
                    if width==128 and case=="ontology":
                        self.assertGreater(runs["strict"]["sp_seeks"],a["sp_seeks"])
                        self.assertGreater(runs["late"]["po_bytes"],a["po_bytes"])
                        self.assertLess(runs["strict"]["peak_axis"],runs["solo"]["peak_axis"])
                        self.assertGreater(runs["strict"]["peak"],a["peak"])
        self.assertEqual(seen,66)


if __name__=="__main__":
    unittest.main()
