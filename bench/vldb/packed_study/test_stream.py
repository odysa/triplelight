"""Check the zero-call inclusion, its size condition, and the pinned geometry."""
from itertools import permutations, product
from hashlib import sha256
import json
from pathlib import Path
import unittest

from pos_oracle import Frame, charge, greedy
from pos_stream import WD, WD_FILES, WD_MANIFEST, WD_PREDICATES, WD_ROWS, verify
import stream_controls
from stream_certificate import BUDGET, capacity


def solutions(frames, q, call, cap):
    refs = tuple(i for i, f in enumerate(frames) if f.donor)
    for flags in product((False, True), repeat=len(refs)):
        chosen = {i for i, flag in zip(refs, flags) if flag}
        score = charge(frames, chosen, False, q, call, limit=cap)["score"]
        yield chosen, score


class Stream(unittest.TestCase):
    def test_immutable_replays_match_all_prior_physical_controls(self):
        root = Path(__file__).resolve().parents[2] / "results/vldb-pos-stream-v1"
        seal = sha256()
        for file in sorted(root.iterdir()):
            seal.update(file.name.encode()+b"\0"+file.read_bytes())
        self.assertEqual(seal.hexdigest(),
                         "ec2f53c3e89f14aa8f4c7a62025d13e45df3174c7f4481cdf6c0055751bf9e84")
        result = stream_controls.check(root)
        self.assertEqual(result["totals"], dict(costs=108, certified=36, optimal=36, prices=36))
        self.assertIn("195313664  maximum resident set size", (root / "capacity.txt").read_text())

    def test_reject_trace_or_geometry_substitution(self):
        path = Path(__file__).resolve().parents[2] / "results/vldb-pos-stream-v1/compact-v6.json"
        record = json.loads(path.read_bytes())
        record["run"]["raw"] = record["run"]["raw"].replace("references=114", "references=1", 1)
        with self.assertRaises(ValueError):
            verify(record)
        record = json.loads(path.read_bytes())
        record["graph"] = WD
        with self.assertRaises(ValueError):
            verify(record)

    def test_wd_snapshot(self):
        wave = Path(__file__).resolve().parents[2] / "results/vldb-wave48/import.json"
        recorded = json.loads(wave.read_bytes())
        self.assertEqual((WD, WD_FILES, WD_MANIFEST, WD_PREDICATES, WD_ROWS), tuple(
            recorded[k] for k in ("graph", "files_bytes", "manifest_sha256", "predicates", "triples")))
        geometry = capacity(WD_ROWS, WD_PREDICATES)
        self.assertEqual(geometry["legacy"], 650885296)
        self.assertEqual(geometry["compact"], 219971296)
        self.assertLess(geometry["compact"], BUDGET)
        self.assertGreater(geometry["legacy_psodir"], BUDGET)

    def test_permutations_and_mixed_keys_exhaustive(self):
        count = 0
        lengths = ((27, 0), (34, 27), (41, 44), (50, 57))
        sets = product(product(lengths, repeat=3), product((1, 2), repeat=3),
                       product((False, True), repeat=2), permutations(range(3)))
        for sizes, multiplicities, following, slots in sets:
            frames = [Frame(m, same, *size, slot)
                      for size, m, same, slot in zip(sizes, multiplicities, (False, *following), slots)]
            for q, c in ((100, 64), (1000, 10), (1000, 64)):
                lo, hi = greedy(frames, q, c), greedy(frames, q, 0)
                answers = list(solutions(frames, q, c, 100))
                opt = min(cost for _, cost in answers)
                self.assertEqual(opt, min(cost for s, cost in answers if lo <= s <= hi))
                g = charge(frames, lo, False, q, c, limit=100)
                floor = charge(frames, hi, False, q, c, limit=100)["extents"]
                self.assertLessEqual(g["score"] - q*c*(g["extents"] - floor), opt)
                count += 1
        self.assertEqual(count, 36864)

    def test_dropping_size_condition_can_require_two_cuts(self):
        frames = [Frame(1, False, 29, 0, 0), Frame(1, True, 54, 65, 1), Frame(1, True, 29, 0, 2)]
        self.assertEqual(greedy(frames, 1000, 0), set())
        local, donor = list(solutions(frames, 1000, 64, 80))
        self.assertEqual(donor[0], {1})
        self.assertLess(donor[1], local[1])
        self.assertEqual([charge(frames, chosen, True, 1000, 64, limit=80)["extents"]
                          for chosen, _ in (local, donor)], [3, 1])
