"""Synthetic only. Both transfer lanes, direct returns and refused lanes."""

from copy import deepcopy
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import audit
import demand
import transfer


class TestDemand(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.name = "training"
        self.path = self.root / f"l4-{self.name}" / "rows.bin"
        self.path.parent.mkdir()
        self.prior = dict(rows=0, predicate=7, left=[[0, 1]], right=[[1, 4]])

    def write(self, data):
        keys = sorted(set(data))
        self.path.write_bytes(b"".join(struct.pack("<QQQ", *r) for r in keys))
        self.prior["rows"] = len(keys)
        return self.prior

    def test_seen_terms_cannot_reappear_on_either_axis(self):
        prior = self.write(
            [(0, 7, 1), (1, 7, 3), (2, 7, 0), (2, 7, 2), (3, 9, 4), (3, 10, 4)]
        )
        self.assertEqual(demand.choose(self.path, prior), [(7, 1), (9, 1)])
        self.assertEqual(
            demand.anchors(self.path, prior, self.name, "new-roots", 7), [(2, 7, 2)]
        )
        self.assertEqual(
            demand.reverse({0: [1], 1: [0, 2]}, 0, [[0, 1], [1, 1], [2, 1]]), [2, 1, 2]
        )

    def test_fewer_than_sixteen_edges_refuse_with_no_replacement(self):
        prior = self.write([(x, 7, x + 1) for x in range(17)])
        self.assertEqual(demand.choose(self.path, prior), [(7, 15), (None, 0)])
        for lane, (p, n) in zip(
            demand.LANES, demand.choose(self.path, prior), strict=True
        ):
            event = dict(name=self.name, p=p, candidates=n, lane=lane, ineligible=True)
            transfer.verify_arm(self.name, lane, event, {}, prior, self.path)
            with self.assertRaises(ValueError):
                transfer.verify_arm(
                    self.name, lane, {**event, "packet": {}}, {}, prior, self.path
                )

    def test_both_lanes_with_mutations(self):
        rows = [(i, p, (i + 1) % 29) for i in range(29) for p in (7, 8)]
        rows.extend((i, 8, i) for i in range(5, 20))
        rows.extend((i, 9, i) for i in range(21))
        prior = self.write(rows)
        packet = self.root / f"{self.name}.json"
        packet.write_text(json.dumps(prior))
        args = SimpleNamespace(
            exe=Path(os.environ["HEAD_EXE"]),
            exe_sha256=audit.digest(os.environ["HEAD_EXE"]),
            sources=self.root,
            packets=self.root,
            out=self.root / "result.jsonl",
        )
        expected = {self.name: (audit.digest(self.path), audit.digest(packet))}
        with (
            patch.object(audit, "PANELS", expected),
            patch.object(transfer, "NAMES", (self.name,)),
        ):
            transfer.run(args)
            (event,) = transfer.verify(args.out, args.sources)
        self.assertEqual([a["p"] for a in event["arms"]], [7, 8])
        original = event["arms"][1]
        self.assertGreaterEqual(original["packet"]["pairs"], 17)
        for change in ("old", "transfer", "charge", "chain"):
            arm = deepcopy(original)
            if change == "old":
                arm["packet"]["left"][0][0] = 0
            elif change == "transfer":
                arm["p"] = 7
            elif change == "charge":
                arm["cases"]["funded_cache"]["counters"]["funding"]["left"] += 8
            else:
                arm["packet"]["distance"][0][0] += 1
            with self.assertRaises(ValueError):
                transfer.verify_arm(
                    self.name, arm["lane"], arm, event, prior, self.path
                )
