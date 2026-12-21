"""Independent checks for the lexicographic sweep and indivisible-leaf bounds."""
from io import BytesIO
from itertools import combinations, product
from pathlib import Path
import random
import unittest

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


class Grid(unittest.TestCase):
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
