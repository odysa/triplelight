"""Independent checks for the lexicographic sweep and indivisible-leaf bounds."""
from io import BytesIO
from itertools import combinations, product, pairwise
from pathlib import Path
import json
import random
import unittest

import band_model
import overlap_model
import disk_panel
import grid_model
import page_check

ROOT = Path(__file__).resolve().parent / "evidence"


def partitions(entries, k):
    """Enumerate unordered partitions without duplicate block permutations."""
    if not entries:
        yield []
        return
    for tail in combinations(entries[1:], k-1):
        block = (entries[0], *tail)
        remainder = [row for row in entries if row not in block]
        for suffix in partitions(remainder, k):
            yield [block, *suffix]


def describe(block):
    columns = list(zip(*block))
    return len(block),page_check.Descriptor(0, tuple(map(min,columns)),tuple(map(max,columns)))


def cut_peak(blocks,q):
    return max(sum(sum(row[axis] >= t for row in block)
                   for block in blocks if min(row[axis] for row in block) < t)
               for axis in range(3) for t in range(1,q))


def observations(mode,k,revision):
    ledger=ROOT/f"bands-{mode}-{k}-v{revision}.jsonl"
    builds={r["case"]:r for r in map(json.loads,ledger.read_text().splitlines()) if r.get("task")=="build"}
    scans=list(disk_panel.replay(ledger))
    for r in builds.values():
        e,=r["events"]
        disk_panel.require(e["framing"]==52*e["parts"]+28*e["windows"]+8*r["audit"]["nodes"]+28,"framing")
    return builds,scans


class Grid(unittest.TestCase):
    def test_weighted_thresholds_on_mixed_shapes(self):
        rng = random.Random(913)
        for q,t,k,w in [(4,1,4,2),(4,2,8,2),(5,3,15,4),(8,2,16,4)]:
            entries = list(product(range(q),range(t),range(q)))
            bound = grid_model.weighted_bound(q,t,k,w)
            for _ in range(100):
                rng.shuffle(entries)
                blocks = [entries[i:i+k] for i in range(0,len(entries),k)]
                self.assertGreaterEqual(cut_peak(blocks,q),bound)

    def test_online_and_known_window_census(self):
        rng = random.Random(110)
        for n,k in [(1,1),(7,3),(3589,3),(4097,1),(20741,5)]:
            for cardinality in [1,2,32]:
                rows = sorted((i//127, rng.randrange(cardinality), i) for i in range(n))
                raw = b"".join(page_check.TRIPLE.pack(*row) for row in rows)
                for mode in ["auto","online",*band_model.MODES,*overlap_model.MODES]:
                    cuts = dict(epochs=0, windows=0, largest=0, groups=0, mixed=0, extra=0, fallback=0, ops_rows=0)
                    strips = list(page_check.adaptive(BytesIO(raw),n,k,mode,cuts))
                    self.assertEqual(rows,sorted(row for strip in strips for row in strip))
                    self.assertTrue(all(len(strip) == k for strip in strips[:-1]))
                    leaves = list(map(describe,strips))
                    estimate = grid_model.adaptive_dimensions(n,k,k,mode,cardinality)
                    self.assertLessEqual(cuts["largest"],estimate["largest"])
                    self.assertLessEqual(cuts["groups"],estimate["groups"])
                    for order in range(6):
                        stats = grid_model.fences(leaves,k,order)
                        bound = grid_model.adaptive_limits(n,k,k,order,cuts)
                        self.assertLessEqual(stats["fence_active"],bound["active_bound"])
                        self.assertLessEqual(stats["fence_pending"],bound["pending_bound"])
                        self.assertLessEqual(24*bound["pending_bound"],estimate["live_bytes"])

    def test_bound_can_improve_while_actual_fragmentation_increases(self):
        rows=[(2,1,0),(3,2,1),(5,2,1),(1,3,0),(4,3,0),(0,3,1)]
        cuts={}
        strips=list(band_model.repartition(rows,2,2,True,cuts))
        self.assertEqual(sorted(rows),sorted(r for s in strips for r in s))
        self.assertEqual((cuts["bound"],cuts["uniform_bound"]),(6,7))
        self.assertEqual((cuts["parts"],cuts["uniform"]),(5,4))

    def test_small_band_optimum_matches_all_boundary_sets(self):
        rng=random.Random(3409)
        for r in [2,3,4]:
            for n in range(1,r*r+1):
                for k in [1,3,7]:
                    rows=sorted([(i,rng.randrange(2*r),rng.randrange(3)) for i in range(n*k-rng.randrange(k))],
                                key=lambda row:(row[1],row[2],row[0]))
                    def all_choices():
                        for cuts in combinations(range(1,n),min(r,n)-1):
                            sizes=[b-a for a,b in zip((0,*cuts),(*cuts,n),strict=True)]
                            if max(sizes)<=r:
                                yield sum(bound for _,_,bound in band_model.emit(rows,k,sizes,False)),sizes
                    sizes,price=band_model.boundaries(rows,k,r)
                    self.assertEqual((price,sizes),min(all_choices()))

    def test_object_ordered_extension_against_all_legal_cut_sequences(self):
        rng=random.Random(581)
        for r in (2,3,4):
            for n in range(1,r*r+1):
                for k in (1,3,5):
                    for tied in (False,True):
                        rows=sorted([(i,rng.randrange(2*r),0 if tied else rng.randrange(4))
                                     for i in range(n*k-rng.randrange(k))],
                                    key=lambda row:(row[1],row[2],row[0]))
                        def all_choices():
                            for cuts in combinations(range(1,n),min(r,n)-1):
                                sizes=[]
                                cost=0
                                for a,b in pairwise((0,*cuts,n)):
                                    band=rows[k*a:k*b]
                                    if b-a>r and any(x[2]>y[2] for x,y in pairwise(band)):
                                        break
                                    sizes.append(b-a)
                                    cost+=(b-a)*len({p for _,p,_ in band})
                                else:
                                    yield cost,sizes
                        sizes,price=band_model.boundaries(rows,k,r,True)
                        self.assertEqual((price,sizes),min(all_choices()))

    def test_bounded_fragment_replays_and_queue_regressions(self):
        count=0
        for width in (128,256):
            for old,new in (("auto","monge"),("online","rolling")):
                before,baseline=observations(old,width,31)
                after,chosen=observations(new,width,31)
                count+=sum(s["n"] for s in baseline+chosen)
                for case,row in after.items():
                    cuts=row["audit"]["cuts"]
                    self.assertEqual(cuts["uniform"],before[case]["events"][0]["parts"])
                    self.assertLessEqual(cuts["parts"],cuts["bound"])
                    self.assertLessEqual(cuts["bound"],cuts["uniform_bound"])
                    if not cuts["changed"]:
                        self.assertEqual(row["image_sha256"],before[case]["image_sha256"])
                for a,b in zip(baseline,chosen,strict=True):
                    for field in ("case","hash","rows","order","file_seeks","directory_bytes"):
                        self.assertEqual(a[field],b[field])
                    self.assertEqual(b["file_read_bytes"],b["file_bytes"])
                    self.assertTrue(b["oracle"])
                if new=="rolling" and width==256:
                    peak=lambda scans:max(s["peak_pending_rows"] for s in scans if s["case"]=="skew")
                    self.assertGreater(peak(chosen),peak(baseline))
                    self.assertLess(after["skew"]["length"],before["skew"]["length"])
        self.assertEqual(count,384)

    def test_already_ordered_bands_leave_extra_predicate_cuts(self):
        count=0
        for width in (128,256):
            for old,new in (("monge","elastic"),("rolling","dynamic")):
                before,baseline=observations(old,width,31)
                after,chosen=observations(new,width,32)
                count+=sum(s["n"] for s in chosen)
                for case,row in after.items():
                    cuts=row["audit"]["cuts"]
                    old_cuts=before[case]["audit"]["cuts"]
                    self.assertEqual(cuts["uniform"],old_cuts["uniform"])
                    self.assertLessEqual(cuts["bound"],old_cuts["bound"])
                    if not cuts["extended"]:
                        self.assertEqual(row["image_sha256"],before[case]["image_sha256"])
                for a,b in zip(baseline,chosen,strict=True):
                    for field in ("case","hash","order","rows","directory_bytes","file_seeks"):
                        self.assertEqual(a[field],b[field])
                self.assertLess(after["skew"]["length"],before["skew"]["length"])
                if new=="dynamic":
                    peak=lambda scans:max(s["peak_pending_rows"] for s in scans if s["case"]=="skew")
                    self.assertGreater(peak(chosen),peak(baseline))
        self.assertEqual(count,192)

    def test_depth_profile_detects_mixed_parents_of_constant_strips(self):
        rows=[(i,i,i%2) for i in range(257)]
        profile=overlap_model.limits(rows,1,0)
        self.assertEqual(profile[191],0)
        self.assertEqual(profile[192],1)
        self.assertEqual(profile[256],65)
        shifted=overlap_model.limits(rows,1,1)
        self.assertEqual(shifted[254],0)
        self.assertEqual(shifted[255],64)

    def test_overlap_admission_replays_and_mixed_results(self):
        count=0
        for width in (128,256):
            for old,new in (("elastic","overlap"),("dynamic","sliding")):
                before,baseline=observations(old,width,33)
                after,chosen=observations(new,width,33)
                count+=sum(s["n"] for s in baseline+chosen)
                for case,row in after.items():
                    cuts=row["audit"]["cuts"]
                    prior=before[case]["audit"]["cuts"]
                    self.assertEqual(cuts["uniform"],prior["uniform"])
                    self.assertLessEqual(cuts["parts"],cuts["bound"])
                    self.assertLessEqual(cuts["bound"],prior["bound"])
                for a,b in zip(baseline,chosen,strict=True):
                    for field in ("case","hash","order","rows","directory_bytes","file_seeks"):
                        self.assertEqual(a[field],b[field])
                    self.assertEqual(b["file_bytes"],b["file_read_bytes"])
                    self.assertTrue(a["oracle"] and b["oracle"])
                braid=after["braid"]["audit"]["cuts"]
                self.assertEqual(braid["ops_rows"],0)
                self.assertGreater(braid["unordered"],0)
                self.assertGreater(2*braid["unordered_rows"],after["braid"]["audit"]["rows"])
                peak=lambda scans,case:max(s["peak_pending_rows"] for s in scans if s["case"]==case)
                self.assertLess(peak(chosen,"braid"),peak(baseline,"braid"))
                if width==256:
                    self.assertGreater(after["braid"]["length"],before["braid"]["length"])
                if width==128 and new=="overlap":
                    self.assertGreater(after["skew"]["length"],before["skew"]["length"])
                if new=="sliding":
                    self.assertGreater(peak(chosen,"cube"),peak(baseline,"cube"))
        self.assertEqual(count,480)

    def test_mixed_prices_against_all_partitions_and_all_endpoint_thresholds(self):
        rng=random.Random(938)
        for r in (2,3,4):
            for m in range(1,r*r+1):
                for k in (1,2,5):
                    n=m*k-rng.randrange(k)
                    rows=sorted([(i,rng.randrange(11),rng.randrange(5)) for i in range(n)],
                                key=lambda r:(r[1],r[2],r[0]))
                    raw=[rows[i:i+k] for i in range(0,n,k)]
                    corners=[describe(strip)[1] for strip in raw]
                    def valid(i,j):
                        return all(sum(d.low[2]<=x<=d.high[2] and d.low[2]!=d.high[2]
                                       for d in corners[i:j])<=2 for x in range(5))
                    first=overlap_model.limits(rows,k,0)
                    self.assertEqual(first[1:],[next(i for i in range(j) if valid(i,j))
                                                for j in range(1,m+1)])
                    t=min(r,m)
                    def prices():
                        for cuts in combinations(range(1,m),t-1):
                            path=(0,*cuts,m)
                            price=0
                            for i,j in pairwise(path):
                                if valid(i,j):
                                    price+=sum(len({p for _,p,_ in strip}) for strip in raw[i:j])
                                elif j-i<=r:
                                    price+=(j-i)*len({p for _,p,_ in rows[k*i:k*j]})
                                else:
                                    break
                            else:
                                yield price,tuple(path[i] for i in overlap_model.priority(0,t)),list(path)
                    path,value=overlap_model.choose(rows,k,r,first)
                    expected,_,witness=min(prices())
                    self.assertEqual((value,path),(expected,witness))

    def test_recorded_resizing(self):
        auto = list(disk_panel.replay(ROOT / "auto-v17.jsonl"))
        online = list(disk_panel.replay(ROOT / "online-v17.jsonl"))
        self.assertEqual(sum(r["n"] for r in auto+online),120)
        for a,b in zip(auto,online,strict=True):
            for field in ("case","batch","order","file_reads","hash","rows","directory_bytes"):
                self.assertEqual(a[field],b[field])
            for r in (a,b):
                self.assertEqual(r["file_read_bytes"],r["file_bytes"])
                self.assertTrue(r["oracle"])
            if a["case"] == "cube":
                self.assertLess(a["file_bytes"],b["file_bytes"])
        for factor in [0,16]:
            scans = list(disk_panel.replay(ROOT / f"thin-{factor}-v17.jsonl"))
            self.assertEqual([s["hash"] for s in scans],[s["hash"] for s in auto if s["case"]=="thin"])

    def test_lower_bound_on_all_two_cube_partitions_and_random_partitions(self):
        rng = random.Random(42)
        for q,k in [(2,2),(2,4),(2,8),(3,3),(3,9),(4,4),(4,8),(4,16)]:
            entries = list(product(range(q),repeat=3))
            def random_partitions():
                for _ in range(100):
                    rng.shuffle(entries)
                    yield [entries[i:i+k] for i in range(0,len(entries),k)]
            bound = grid_model.cube_bound(q,k)
            count = 0
            for blocks in partitions(entries,k) if q == 2 else random_partitions():
                count += 1
                self.assertGreaterEqual(cut_peak(blocks,q),bound)
            if q == 2:
                self.assertEqual(count,{2:105,4:35,8:1}[k])

    def test_ties_and_aligned_subtrees(self):
        rng = random.Random(17)
        for k,r,windows in [(2,8,13),(1,16,17),(2,64,2),(1,128,1)]:
            n = k*r*r*windows-1
            for fixed,second in [(0,1),(1,2),(2,0),(0,None),(1,None),(2,None)]:
                rows = []
                for i in range(n):
                    row = [i]*3
                    row[fixed] = (1<<64)-1
                    if second is not None:
                        row[second] = rng.randrange(3)
                    rows.append(tuple(row))
                raw = BytesIO(b"".join(page_check.TRIPLE.pack(*row) for row in sorted(rows)))
                strips = list(page_check.physical(raw,k,r))
                leaves = list(map(describe,strips))
                self.assertEqual(len(leaves),-(-n//k))
                for order in range(6):
                    for batch in [1,k]:
                        stats = grid_model.fences(leaves,batch,order)
                        bound = grid_model.bounds(n,k,r,batch,order)
                        self.assertLessEqual(stats["fence_active"],bound["active_bound"])
                        self.assertLessEqual(stats["fence_pending"],bound["pending_bound"])

    def test_measured_scans_and_matched_controls(self):
        layout = list(disk_panel.replay(ROOT / "grid-v16.jsonl"))
        base = list(disk_panel.replay(ROOT / "grid-control-v16.jsonl"))
        self.assertEqual(sum(r["n"] for r in layout),48)
        for a,b in zip(layout,base,strict=True):
            for field in ("case","batch","order","file_reads","hash","rows","directory_bytes"):
                self.assertEqual(a[field],b[field])
            self.assertEqual(a["amplification"],1)
            self.assertEqual(a["reopened"],0)
            self.assertTrue(a["oracle"] and b["oracle"])
            if a["case"] == "cube":
                self.assertLessEqual(a["rank_peak"]-a["peak_pending_rows"],7)
                self.assertGreater(a["file_bytes"],b["file_bytes"])
            if a["order"] == 5:
                self.assertLess(a["peak_pending_rows"],b["peak_pending_rows"])


if __name__ == "__main__":
    unittest.main()
