"""Validate direct degree work without appealing to the exception schedule."""

from collections import Counter
from copy import deepcopy
import json
import unittest

from factor_compressed import inspect
from factor_compressed_cases import ARMS, ORDERS, POLICIES, WITH_DIRECT, cases, schedule
from factor_compressed_check import compare, direct_width
from factor_source import COUNTERS, by_consumer, prior
from test_factor_compressed import DOMAIN, record


def direct(policy, width):
    """The same four-key fixture used in the ordered schedule tests."""
    ref = record("joined", policy)
    plan = ref["logical"]
    base = plan["base_probes"]
    seeks = 0 if base == 2 else DOMAIN.mandatory_seeks
    row = ("plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=20 descriptor_bytes=96 "
           f"components=1 exceptions=0 seeks={seeks} counts={base - seeks + 4 * width} "
           "repeated=0 corrections=0")
    if policy != "scalar":
        row += (f" joined=1 live=4 base_probes={base} root_requests=1 root_lists=2 "
                f"root_declines={plan['root_declines']} root_keys={plan['root_keys']}")
    choices = b"\n".join(json.dumps(item).encode() for item in ref["choices"])
    return inspect((row + " outcome=accepted\n").encode(), "direct", policy != "scalar", choices)


class Direct(unittest.TestCase):
    def test_every_start_and_explicit_direct_counts(self):
        starts = list(schedule(1024, WITH_DIRECT))
        self.assertEqual(len(starts), 14 * 12 * 12 * 2)
        first, positions = Counter(), Counter()
        for i in range(0, len(starts), 2):
            (a, x), (b, y) = starts[i:i + 2]
            self.assertEqual(a, dict(b, traced=not b["traced"]))
            self.assertEqual(x, y)
            first[x.name, a["route"], a["traced"]] += 1
            positions[x.name, a["route"], (i // 2) % len(WITH_DIRECT)] += 1
        self.assertEqual(set(first.values()), {6})
        self.assertEqual(set(positions.values()), {1})
        self.assertEqual(len(positions), 14 * 12 * 12)
        widths = {item.name: direct_width(item) for item in cases(1024)}
        self.assertEqual(widths["joined_guard"], 1)
        self.assertEqual(widths["guarded"], 2)
        self.assertEqual(widths["duplicate_groups"], 2)

    def test_per_occurrence_degrees_and_live_counters(self):
        plans = {f"{mode}/{policy}": record(mode, policy) for mode in ORDERS for policy in POLICIES}
        plans.update({f"direct/{policy}": direct(policy, 1) for policy in POLICIES})
        work = compare(plans, DOMAIN, 1)
        self.assertEqual(work["suffix"], dict(direct=4, joined=8, follow=5))
        self.assertEqual(work["probes"]["direct/packed"], 6)
        self.assertEqual(work["probes"]["direct/cursor"], 1031)
        with self.assertRaises(ValueError):
            compare(plans, DOMAIN, 2)
        for field in ["root_keys", "live", "base_probes", "seeks", "counts", "exceptions"]:
            altered = deepcopy(plans)
            altered["direct/packed"]["logical"][field] += 1
            with self.assertRaises(ValueError):
                compare(altered, DOMAIN, 1)

    def test_prior_losses_and_zero_byte_ties(self):
        sample = {key: [0] * len(ARMS) for key in COUNTERS}
        case = dict(initial=sample, reference={}, eligible=True)
        original = {"a": case}
        sample["index_bytes"][ARMS.index("follow/packed")] = 7
        larger = {key: [0] * 4 + values for key, values in sample.items()}
        larger["index_bytes"][WITH_DIRECT.index("joined/packed")] = 5
        current = {"a": dict(case, initial=larger)}
        result = prior(original, current, "initial")
        self.assertEqual(result["eligible_packed_vs_scalar"], {"equal_to_more": 1, "more_to_more": 1})
        self.assertEqual(result["all_repeated"]["index_bytes"], {"equal": 7, "more": 1})
        larger.update(cpu_ns=[0] * 12, elapsed_ns=[0] * 12,
                      logical=dict(suffix=dict(direct=0, joined=0, follow=0)))
        seen = by_consumer(current, "initial")
        self.assertEqual(seen["conserved"], dict(joined=1, follow=1))
        larger["probes"][WITH_DIRECT.index("direct/packed")] += 1
        with self.assertRaises(ValueError):
            by_consumer(current, "initial")

    def test_limiting_twofold_losses(self):
        from factor_follow import base

        for d in (2, 4, 32, 1024):
            n = 2
            live = (True, False, True, False) * (d // 2)
            distractors = (True, False, False, True) * (d // 2)
            for posting, worst in [(live, "joined"), (distractors, "follow")]:
                a, w, direct_cost, misses, hits = base(n, live, [posting], False)
                work = dict(follow=a, joined=w)
                # Replace the simulated mandatory cost n(d+1) by n.
                self.assertEqual(work[worst] - n * d, n + 2 * d)
                self.assertEqual(direct_cost - n * d, n + d)
                self.assertEqual((misses, hits), (0, d - 1) if worst == "joined" else (d // 2, 0))
