"""Exercise the fixed slot model, accounting and complete holdout matrix."""
from collections import Counter
from itertools import product
from random import Random
import unittest

from check_patch import admission, contrast, trace
from donor_pairs import schedule
from donor_prefixes import sessions
import patch_oracle
from patch_panels import GRAPHS, PAIRS, PREFIXES, oracle


class Patches(unittest.TestCase):
    def test_exact_slot_oracle_and_nonadditive_value(self):
        self.assertEqual(patch_oracle.exhaustive(), Counter(instances=2844, budgets=13032))
        chain = dict(lengths=[100]*5, direct=[True]*4, incoming=False)
        requests = [(1, 4, 1)]
        def cost(pins):
            return patch_oracle.evaluate(chain, pins, requests)

        self.assertEqual(cost(set()), cost({2}))
        self.assertGreater(cost({1}), cost({1, 2}))
        # The two cheap interior ranks give no saving without an endpoint.
        self.assertEqual(patch_oracle.curve(chain, [3, 1, 1, 3], requests, 8),
                         [588, 588, 588, 466, 344, 222, 222, 222, 0])

    def test_random_overlapping_requests_and_variable_slot_costs(self):
        random = Random(463)
        for _ in range(96):
            n = random.randint(1, 8)
            weight = [random.choice((0, 0, 1, 2, 3, None)) for _ in range(n)]
            valid = [i in (1, n) and bool(random.randint(0, 1)) or i not in (1, n)
                     for i in range(1, n+1)]
            chain = dict(lengths=[random.randint(27, 2075) for _ in range(n+1)],
                         direct=valid, incoming=False)
            demand = [(*sorted(random.sample(range(n+2), 2)), random.randint(1, 5)) for _ in range(7)]
            free = {i for i, w in enumerate(weight, 1) if w == 0}
            pay = [i for i, w in enumerate(weight, 1) if w]
            expected = [float("inf")]*7
            for bits in product((0, 1), repeat=len(pay)):
                chosen = {i for flag, i in zip(bits, pay, strict=True) if flag}
                value = patch_oracle.evaluate(chain, chosen | free, demand)
                for k in range(sum(weight[i-1] for i in chosen), len(expected)):
                    expected[k] = min(expected[k], value)
            self.assertEqual(patch_oracle.curve(chain, weight, demand, 6), expected)

    def test_fixed_matrix_and_controls(self):
        self.assertEqual(len(GRAPHS), 7)
        self.assertEqual(len(list(sessions(PREFIXES))), 10)
        self.assertEqual(len(list(schedule(PAIRS))), 50)
        for name, (store, options) in PAIRS.items():
            if name.endswith("-patch"):
                other, flags = PAIRS[name.removesuffix("-patch")]
                self.assertEqual((store, options), (other, dict(flags, TL_PACKED_CERTIFICATE="patches")))

    def test_adverse_positions_and_bounded_slots(self):
        ranks = [i for i in range(10000) if (i*0x9e3779b9 >> 24) & 255 == 0][:11]
        labels = dict.fromkeys(ranks, "patch")
        labels[ranks[-1]] = "dense"
        result = oracle(labels, ranks, set(), True)
        self.assertEqual(result, Counter({"dense.published": 1, "dense.reused": 1,
                                          "patch.published": 8, "patch.reused": 8, "collision": 2}))
        self.assertEqual(oracle(labels, ranks, set(), False),
                         Counter({"dense.published": 1, "dense.reused": 1}))
        blocked = oracle({3:"patch"}, [1, 2, 3, 4], set(), True)
        self.assertEqual(blocked, Counter({"patch.published": 1}))

    def test_exact_charge_and_missing_activations(self):
        arm = "AS-stream-patch"
        lines = ["packed_certificate_pool bytes=608 ranks=3908", "packed_patch_pool bytes=10328"]
        stats = trace(arm, lines, False)
        admission(arm, stats, 1000206)
        for n in ("42", "1", "10240"):
            with self.assertRaises(ValueError):
                trace(arm, [lines[0], "packed_patch_pool bytes="+n], False)
        with self.assertRaises(ValueError):
            trace("AS-reuse-rank", lines, False)
        with self.assertRaises(ValueError):
            admission(arm, trace(arm, [lines[0]], False), 1000206)
        with self.assertRaises(ValueError):
            trace(arm, lines + ["packed_patches published=1 reused=0"], False)

    def test_one_extra_replay_saves_a_single_rank(self):
        common = dict({"certificate.reused": 2})
        entry = Counter({"osp.calls": 1, "osp.bytes": 120, "access.frames": 1,
                         "access.references": 1, "access.payload_bytes": 22, "access.frame_rows": 256,
                         "access.matched_rows": 256, "access.lane_rows": 256, "access.shared_frames": 1,
                         "access.donor_bytes": 120, "access.donor_rows": 512,
                         "materialized.lane_bytes": 2048, "read.requested_bytes": 142, **common})
        physical = Counter({"all.calls": 2, "all.bytes": 142, "pos.calls": 1, "pos.bytes": 22})
        after = Counter({"patch.reused": 1, **common})
        result = {}
        contrast({"rank": [(entry, physical)], "patch": [(after, Counter())]},
                 "rank", "patch", "example", result)
        result = result["example/patch/rank"]
        self.assertEqual((result["changed"], result["outside"]), ([], []))
        self.assertEqual(result["bytes"]["per_query"], [-142])
