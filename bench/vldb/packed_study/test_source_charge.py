"""Recount completed, historically uncharged dense-target source scans."""
from collections import Counter
import gzip
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2] / "results"
FILTER = re.compile(r"packed_filter mode=(target|fence|carry|sweep|progressive) input_rows=(\d+) "
                    r"target_blocks=(\d+) visits=(\d+) direct_frames=(\d+)")


def old_events(path):
    """The release tests for these archives check their seals and complete rosters."""
    with gzip.open(ROOT / path) as source:
        if path.endswith(".json.gz"):
            for panel in json.load(source)["panels"].values():
                for queries in panel["diagnostics"].values():
                    for lines in queries.values():
                        yield from lines
        else:
            for line in source:
                yield from json.loads(line).get("events", ())


class SourceExposure(unittest.TestCase):
    def test_completed_dense_routes(self):
        cases = {
            "vldb-packed-followups/bgp.json.gz": (0, 0, 0),
            "vldb-packed-followups/confirm.json.gz": (0, 0, 0),
            "vldb-packed-followups/multi.json.gz": (0, 0, 0),
            "vldb-packed-followups/probes.json.gz": (294, 52, 53),
            "vldb-packed-followups/skew.json.gz": (237, 51, 45),
            "vldb-packed-same-boot/gap/samples.jsonl.gz": (16, 0, 0),
            "vldb-packed-same-boot/integrated/samples.jsonl.gz": (18, 4, 0),
            "vldb-packed-same-boot/progressive/samples.jsonl.gz": (86, 4, 16),
            "vldb-target-order-v1/ordered.jsonl.gz": (960, 32, 256),
            "vldb-target-order-v1/scatter.jsonl.gz": (960, 32, 256),
        }
        sizes = Counter()
        for archive, expected in cases.items():
            with self.subTest(archive=archive):
                completed = built = reused = 0
                for event in old_events(archive):
                    self.assertFalse(event.startswith("packed_source "))
                    if not event.startswith("packed_filter "):
                        continue
                    match = FILTER.fullmatch(event)
                    self.assertIsNotNone(match)
                    completed += 1
                    if match[1] == "target":
                        n, blocks, visits, _ = map(int, match.groups()[1:])
                        self.assertGreater(blocks, 0)
                        self.assertIn(visits, (0, blocks))
                        built += visits == blocks
                        reused += visits == 0
                        sizes[n] += 1
                self.assertEqual((completed, built, reused), expected)
        self.assertEqual(sizes, {257: 647, 5578: 77, 11398: 77})
        self.assertEqual(tuple(map(sum, zip(*cases.values()))), (2571, 175, 626))
