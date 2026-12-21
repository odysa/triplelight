"""Replay the third same-boot study and stress the locality accounting."""
import gzip
import json
from pathlib import Path
import unittest

import gap_geometry
import gap_release

ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-same-boot"


class GapTrial(unittest.TestCase):
    def test_gcp_replay(self):
        self.assertEqual(gap_release.check(ROOT), dict(
            records=dict(build=10, query=6144, trace=292), completed=dict(http=3072, ids=3072),
            zero_resident_workers=768, demand_changes=[], alternative_reversals=9,
            outcomes=dict(both_faster=2059, both_slower=559, reversal=390),
            interactions=192, effect_reversals=62))

    def test_replica_extents(self):
        def read(name):
            return gzip.decompress((ROOT / "gap" / name).read_bytes())

        record = json.loads(read("geometry.json.gz"))
        files = gap_release.inventory(map(json.loads, read("samples.jsonl.gz").splitlines()))
        costs = gap_geometry.analyze(record, files)
        for suffix, calls, pages in (("ordered", 2, 4), ("observed", 42, 42)):
            sparse = costs[f"combined/{suffix}"]["sparse"]
            self.assertEqual(sparse, dict(pos_calls=calls, pos_pages=pages, queries=2,
                                         pos_bytes=9488, frames=42, donor_pages=0))
        for suffix, calls in (("observed", 4002), ("ordered", 11)):
            long = costs[f"combined/{suffix}"]["long"]
            self.assertEqual(long["pos_calls"], calls)
            self.assertEqual(long["donor_bytes"], 186368)
        frame = next(x for x in record["frames"]["combined"] if len(x) == 5)
        first = frame[3]
        frame[3] = 0
        with self.assertRaisesRegex(ValueError, "bad OSP"):
            gap_geometry.physical(record, files)
        frame[3] = first
        frame[0] += 1
        with self.assertRaisesRegex(ValueError, "invalid POS"):
            gap_geometry.physical(record, files)

    def test_boundaries(self):
        # Read one row from either side of a logical seam. Two descriptors
        # overlapping the same page still incur two independent donor reads.
        refs = [[24, 22, 4095, 100, 45], [46, 22, 4195, 45, 0]]
        self.assertEqual(gap_geometry.reads(refs, 255, 257), dict(
            pos_calls=1, pos_bytes=44, pos_pages=1, frames=2, donor_calls=2,
            donor_pages=2, donor_bytes=190))
        self.assertEqual(gap_geometry.reads(refs, 256, 257)["donor_bytes"], 45)
        frames = [[24 + 4096 * i, 4096] for i in range(65)]
        self.assertEqual(gap_geometry.reads(frames, 0, 64 * 256)["pos_calls"], 1)
        self.assertEqual(gap_geometry.reads(frames, 0, 64 * 256 + 1)["pos_calls"], 2)
        self.assertEqual(gap_geometry.reads(frames[::-1], 0, 64 * 256 + 1)["pos_calls"], 65)
