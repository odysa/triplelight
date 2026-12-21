"""Cross-check deferred seeks, including the extremal intervals and complete attempt order."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import unittest

from factor_compressed import inspect
from factor_compressed_cases import POLICIES, WITH_DEFER, cases, graph, schedule
from factor_compressed_check import compare, reference
from factor_defer import audit, exhaustive
from factor_scope import digest
from test_factor_compressed import DOMAIN, record
from test_factor_panel import explicit
from test_factor_source import direct

FOLDER = Path(__file__).resolve().parents[2] / "results/optional-defer"
REFERENCE = "375a867ff2bd26bcd8e18369561bcedd7eb691b00a7945850df40729355c6c8a"


def delayed(policy):
    """Fully aligned, one posting, one initial seek and three point hits."""
    expected = record("follow", policy)
    log = expected["logical"]
    base = log["base_probes"]
    data = ("plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=12 descriptor_bytes=96 "
            "heads_bytes=16 heads_refused=0 components=1 exceptions=1 "
            f"seeks={log['seeks']} counts={log['counts']} repeated=4 corrections=4 "
            "races=0 abandoned=0 intersections=1 meetings=4 last_candidates=0 unions=1 sources=1 "
            f"aliases=0 joined=1 live=4 base_probes={base} credits=0 point_reads=3 point_hits=3 "
            "initial_reads=0 deferred_misses=0")
    if policy != "scalar":
        data += (f" root_requests=1 root_lists=2 root_declines={log['root_declines']} "
                 f"root_keys={log['root_keys']}")
    decisions = b"\n".join(json.dumps(r).encode() for r in expected["choices"])
    return inspect((data+" outcome=accepted\n").encode(), "defer", policy != "scalar", decisions)


class Delayed(unittest.TestCase):
    def test_independent_interval_model_and_extremal_prices(self):
        body = (FOLDER / "reference.json").read_bytes()
        self.assertEqual(digest(body), REFERENCE)
        self.assertEqual((json.dumps(exhaustive(), sort_keys=True, indent=2) + "\n").encode(), body)
        self.assertEqual(sum(item["assignments"] for item in json.loads(body).values()), 196608)
        for r in (1, 2, 3, 24, 1024):
            live = (1 << (2 * r + 2)) - 1
            matches = sum(1 << (2 * k + 1) for k in range(r))
            self.assertEqual(audit(live, [matches]), (3 * r + 3, 2 * r + 4, 2 * r + 3, r, 0))

    def test_schedule_and_extra_explicit_answers(self):
        positions = Counter()
        cases_seen = Counter()
        for i, (plan, item) in enumerate(schedule(1024, WITH_DEFER)):
            positions[item.name, plan["route"], (i // 2) % 16, plan["traced"]] += 1
            cases_seen[item.name] += 1
        self.assertEqual(len(positions), 16 * 16 * 16 * 2)
        self.assertEqual(set(positions.values()), {1})
        self.assertEqual(set(cases_seen.values()), {512})
        text = b"".join(graph(1024))
        facts = [line.split()[:3] for line in text.splitlines()]
        tail = list(cases(1024, WITH_DEFER))[14:]
        self.assertEqual([item.name for item in tail], ["one", "repeated_sparse"])
        for item, live in zip(tail, (1, 1024), strict=True):
            self.assertEqual(explicit(facts, item.body), item.count)
            self.assertEqual(reference(item, text).live, live)

    def test_independent_costs_and_rejected_changes(self):
        plans = {f"{mode}/{policy}": record(mode, policy) for mode in ("joined", "follow")
                 for policy in POLICIES}
        plans.update({f"direct/{p}": direct(p, 1) for p in POLICIES})
        plans.update({f"defer/{p}": delayed(p) for p in POLICIES})
        state = compare(plans, DOMAIN, 1, True)
        self.assertEqual(state["suffix"], dict(direct=4, joined=8, follow=5, defer=5))
        self.assertEqual(state["probes"]["defer/packed"], 7)
        for key in ["initial_reads", "deferred_misses", "counts", "point_hits", "credits", "seeks"]:
            altered = deepcopy(plans)
            for p in POLICIES:
                altered[f"defer/{p}"]["logical"][key] += 1
            with self.assertRaises(ValueError, msg=key):
                compare(altered, DOMAIN, 1, True)

    def test_static_adversarial_posting(self):
        from factor_defer_adversary import exhaustive as transcripts

        result = transcripts()
        self.assertEqual(result, {"transcripts": 29523, "equal": 401})
        stored = (FOLDER / "adversary.json").read_bytes()
        self.assertEqual((json.dumps(result, indent=2, sort_keys=True) + "\n").encode(), stored)

    def test_frozen_synthetic_archive(self):
        from factor_compressed_report import compact, reduce
        from factor_defer_report import reduce as compare

        archive = FOLDER / "trials.jsonl.gz"
        report = FOLDER / "report.json"
        audit = FOLDER / "consumers.json"
        self.assertEqual(digest(archive.read_bytes()), "9d1bd2d90682d4184e49b082f31f6adf09e17e68eb19d4001384fe373fffd361")
        self.assertEqual(digest(report.read_bytes()), "be1450895534e866a27d6f33f25852db6d56afea9a8145a584071be35c260cfb")
        self.assertEqual(digest(audit.read_bytes()), "a9d94e7b1947996b7c592175505c8c26d748582d94f0a41ea13e6d1326130acc")
        replay = compact(reduce(archive, WITH_DEFER))
        self.assertEqual(replay["host"]["worker"]["revision"], "09689f67fdbb7281f0d06e391067beb90e9215e9")
        self.assertEqual((json.dumps(replay, sort_keys=True, indent=2) + "\n").encode(), report.read_bytes())
        measurements = compare(report)
        self.assertEqual((json.dumps(measurements, sort_keys=True, indent=2) + "\n").encode(), audit.read_bytes())
        for size, panel in replay["panels"].items():
            self.assertEqual(panel["processes"], 8192)
            self.assertEqual(panel["outcomes"], {"ok": 16384})
            self.assertFalse(panel.get("incomplete"))
            self.assertEqual(len(panel["cases"]), 16)
            for phase in ("initial", "repeat"):
                paired = measurements["panels"][size][phase]
                self.assertEqual(paired["eligible"], 14)
                for repeated in paired["repeated"].values():
                    self.assertEqual(repeated, {"equal": 14 * 12})
                for model in paired["contrast"]["probes"].values():
                    fixed = model["comparisons"]["fixed"]
                    self.assertLessEqual(fixed["max_ratio"], 1.5)
                    self.assertEqual([fixed[k] for k in ("fewer", "equal", "more")], [1, 1, 12])
                for model in paired["contrast"]["index_bytes"].values():
                    self.assertEqual(model["comparisons"]["fixed"]["equal"], 14)
        large = replay["panels"]["16384"]["cases"]["alternating_join"]
        direct, ordered, eager, deferred = large["initial"]["probes"][2::4]
        self.assertEqual((direct, ordered, eager, deferred), (32770, 32772, 49156, 49153))
