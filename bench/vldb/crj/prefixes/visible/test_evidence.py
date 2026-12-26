"""The portable aggregate claims are bound to existing public price registers."""

from fractions import Fraction
from unittest.mock import patch
import json
import unittest

from .. import subset
from . import concordance
from .evidence import RECEIPT, rebuild, verify


class PublicEvidence(unittest.TestCase):
    def test_price_composition_and_witnesses(self):
        result = verify()
        reports = result["reconstructed_reports"]
        for arm, groups in result["public_ledger"].items():
            for price, total in groups["all"]["prices"].items():
                parts = [groups[k]["prices"][price] for k in ("large", "small")]
                for key in ("paid", "historical_opt"):
                    self.assertEqual(total[key], sum(p[key] for p in parts))
                self.assertEqual(Fraction(total["ratio"]), Fraction(total["paid"], total["historical_opt"]))
                for scope in ("request", "predicate"):
                    interval = reports[scope]["arms"][arm]["visible"]["prices"][price]
                    self.assertEqual(interval["ratio_max"], parts[1]["ratio"])
            self.assertGreater(Fraction(groups["all"]["worst_common_price_ratio"]), 5)
            self.assertLess(Fraction(groups["small"]["worst_common_price_ratio"]), 2)
            self.assertEqual(reports["concordance"]["policies"][arm]["pi_digests_equal"], 9)

    def test_unregistered_fields_and_changed_bounds_fail(self):
        receipt = json.loads(RECEIPT.read_bytes())
        event = receipt["profiles"]["request"]["paired"]["prices"]["events"]
        event["unregistered"] = 1
        with self.assertRaises(ValueError):
            rebuild(receipt)
        del event["unregistered"]
        event["upper"] += 1
        with self.assertRaises(ValueError):
            rebuild(receipt)

    def test_cross_recorder_match_requires_the_same_small_bytes(self):
        frame = dict(sha256="a"*64, bytes=2, records=1)
        controls = dict.fromkeys(("cgroup_v2", "reference_sha256", "blank_node_check",
                                  "reference_variant", "cross_variant", "stats"))
        sample = dict(case="example", typed=[0, "b"*64], trace=dict(batches=[dict.fromkeys(
            (*subset.COUNTS, "seeks", "counts"), 0)]))
        small = dict(sample, crj_tape=frame)
        big = dict(sample, crj_tape=dict(frame, batches=[dict(trace_status="complete")]))
        target = dict(id=concordance.LARGE, edges=1, events=2, pairs=1, ratio="2", opt=1)
        result = dict(requests=[target], stages=dict(typed_answers=1), evidence=dict(identical_transcript=1),
                      private_bytes_checked=True, identical_with_verified_answer={})

        def capture(folder, arm, wide):
            return dict(controls, binaries=dict(ids=str(wide))), [big if wide else small], result

        with patch.object(concordance, "_capture", side_effect=capture):
            folders = list(range(4))
            report = concordance.compare(folders)
            self.assertEqual(report["policies"]["paired"]["pi_digests_equal"], 1)
            frame["sha256"] = "c"*64
            with self.assertRaisesRegex(ValueError, "different common frame"):
                concordance.compare(folders)
