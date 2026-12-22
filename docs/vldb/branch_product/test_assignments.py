"""Check the admission boundary and the order of the separately scheduled follow-up."""

from collections import Counter
from pathlib import Path
import unittest
from unittest.mock import patch

from . import assignments as a
from audit_pack import parse
from factor_scope import digest

ROOT = Path(__file__).resolve().parents[3] / "bench/results/wd-chain-product"


def generated():
    out = {}
    for stage, n in a.SIZE.items():
        out[stage] = [a.Job(f"{stage}{i}", f"{stage}-{i}".encode(), i + 2 if stage == "multiple" else 1,
                            2, i % 5, stage == "long") for i in range(n)]
    return out


class Assignment(unittest.TestCase):
    def test_registration(self):
        entry = (ROOT / "registration.json").read_bytes()
        self.assertEqual(digest(entry), "199f646c34812abbe982cc4204c4a3800c26aa7ce9a6b3a87f4755185f15e625")
        plan = parse(entry)
        self.assertEqual(plan["attempts"], 146)
        self.assertEqual(plan["order"], ["multiple", "long", "single"])
        self.assertEqual(plan["limits"]["timeout"], 3)
        self.assertEqual(plan["projection"], a.capture.REGISTERED)
        self.assertEqual(plan["limits"]["memory_mb"], 1024)
        for stage, modes in a.STAGES.items():
            part = a.stage(plan, stage)
            self.assertEqual(part["controls"], list(modes))
            self.assertEqual(part["attempts"], a.SIZE[stage] * 2)
            self.assertNotIn("stages", part)

    def test_order_and_modes(self):
        groups = generated()
        proof = a.lock(groups, "0" * 40)
        for stage, modes in a.STAGES.items():
            order = list(a.order(groups[stage], modes))
            self.assertEqual(Counter(m for _, m, _ in order), {m: a.SIZE[stage] for m in modes})
            for i, job in enumerate(groups[stage]):
                pair = [(rotation, m) for rotation, m, item in order if item == job]
                self.assertEqual(pair, [(i % 2, modes[i % 2]), (i % 2, modes[1 - i % 2])])
            groups[stage].reverse()
            revised = a.lock(groups, "0" * 40)
            changed = [s for s in a.STAGES if proof["stages"][s] != revised["stages"][s]]
            self.assertEqual(changed, [stage])
            groups[stage].reverse()

    def test_isolation(self):
        with patch.dict("os.environ", TL_FACTOR_PRODUCT="guarded", TL_OPTIONAL_MASS="chain-race",
                        TL_FACTOR_ANCHORS="product", TL_PACKED_BORROW="split"):
            for mode, allowed in (("off", {}), ("chain", {"TL_OPTIONAL_MASS": "chain"}),
                                  ("chains", {"TL_FACTOR_PRODUCT": "chains"})):
                flags, limits = a.settings(mode, None)
                own = {k: v for k, v in flags.items() if k.startswith(("TL_FACTOR_", "TL_OPTIONAL_", "TL_PACKED_"))}
                self.assertEqual(own, allowed)
                self.assertEqual(flags["TRIPLELIGHT_TRACE_PLAN"], "1")
                self.assertEqual(limits, a.LIMITS)
