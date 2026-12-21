"""Independent donor geometry, paired-key schedule and hardware read identities."""
from collections import Counter
import unittest

from check_donor import paired
from check_pairs import SLOTS, traffic
from check_prefixes import oracle
from donor_oracle import LIMIT, plan
from donor_pairs import ARMS, schedule


def frame(i, complete=True, uniform=True, width=100, at=None):
    offset = 128+i*width
    return (i, i*22 if at is None else at, (offset, 7, 255, width, i, width, i+1),
            complete, uniform)


class Prefixes(unittest.TestCase):
    def test_exact_group_cap_and_carry_across_calls(self):
        result = plan([frame(i) for i in range(18)])
        self.assertEqual((result["references"], result["lane"], result["grouped"]), (18, 17, 16))
        self.assertEqual(result["saved"], 1700)
        self.assertEqual(oracle(result, "AS-run")["access.donor_bytes"], 1900)
        self.assertEqual(oracle(result, "AS-run")["access.donor_rows"], 19*256)
        groups = plan([frame(i, width=LIMIT//3) for i in range(6)])
        self.assertEqual(groups["grouped"], 3)
        self.assertEqual(groups["lane"], 5)

    def test_holes_mixed_donors_and_partial_cuts(self):
        broken = plan([frame(0), frame(2)])
        self.assertEqual((broken["grouped"], broken["lane"]), (0, 0))
        split = plan([frame(0), frame(1, at=999)])
        self.assertEqual((split["grouped"], split["lane"]), (0, 1))
        mixed = plan([frame(0), frame(1, uniform=False), frame(2)])
        self.assertEqual((mixed["grouped"], mixed["lane"], mixed["raw"]), (2, 1, 100))
        self.assertEqual(oracle(mixed, "AS-run")["access.donor_bytes"], 600)
        self.assertEqual(oracle(mixed, "AS-run")["access.donor_rows"], 7*256)
        partial = plan([frame(0), frame(1, False, False), frame(2)])
        self.assertEqual((partial["grouped"], partial["lane"], partial["donor_retries"]), (0, 0, 0))
        self.assertEqual(partial["donor_decoded_rows"], 512)

    def test_raw_budget_is_a_separate_cost(self):
        before = Counter({"workspace.admitted": 1, "workspace.admitted.scratch": 35000})
        after = before.copy()
        after["workspace.admitted.scratch"] += LIMIT
        record = paired(before, after, False, True)
        self.assertEqual(record["changed"], [])
        self.assertEqual(record["scratch_delta"]["workspace.admitted"], LIMIT)
        after["workspace.admitted.scratch"] += 1
        with self.assertRaises(ValueError):
            paired(before, after, False, True)

    def test_every_slot_and_donor_identity(self):
        rows = [f"block_cache {name} hits=1 misses=2 pread_calls=3 pread_bytes=70 evictions=0"
                for name in SLOTS]
        osp = Counter({"osp.calls": 3, "osp.bytes": 70})
        result = traffic(rows, osp)
        self.assertEqual(result["all.calls"], 27)
        self.assertEqual(result["all.bytes"], 630)
        with self.assertRaises(ValueError):
            traffic(rows, Counter({"osp.calls": 3, "osp.bytes": 71}))
        with self.assertRaises(ValueError):
            traffic(rows[:-1], osp)

    def test_fresh_and_mirrored_workers_change_only_donor_or_retention(self):
        visits = list(schedule())
        self.assertEqual(len(visits), 5*len(ARMS))
        for transport in ("ids", "http"):
            order = [a for kind, mode, a, turn in visits if kind == "worker" and mode == transport]
            self.assertEqual(order, order[::-1])
        for arm, (store, options) in ARMS.items():
            if "-reuse" in arm:
                first = arm.replace("-reuse", "")
                self.assertEqual((store, options), (ARMS[first][0], dict(ARMS[first][1],
                                                                         TL_PACKED_TAIL="reuse")))
