"""The matched comparison must retain refusals, resource bounds and work."""

import json
import unittest

from .role_archive import check_plan, pair


def panel(**row):
    return {
        "attempts": [
            {"stdout": json.dumps(dict(policy="Reverse", projection="Raw", **row))}
        ]
    }


class TestControls(unittest.TestCase):
    def test_refusal_is_no_answer(self):
        control = panel(failure="query-Budget")
        self.assertEqual(pair(control, control), {"both_refused": 1})
        with self.assertRaisesRegex(ValueError, "partial"):
            pair(control, panel(failure="query-Budget", mass="0"))
        with self.assertRaisesRegex(ValueError, "changed answer"):
            pair(control, panel(mass="0"))
        with self.assertRaisesRegex(ValueError, "duplicate run"):
            pair(control, {"attempts": control["attempts"] * 2})

    def test_protocol_is_fixed_even_if_both_sides_drift(self):
        plan = dict(
            flags=dict(mask_words=2**19, owner_keys=2**20, records=2**22, star=False),
            settings=dict(
                TL_FIBER_GAP="bounded", TL_FIBER_WALK="both", TL_SUCCINCT_CUTS="span"
            ),
            arch="arm64",
            os="Darwin",
            timeout=180,
        )
        check_plan(plan, "v1")
        plan["flags"]["positions"] = False
        check_plan(plan, "v2")
        with self.assertRaisesRegex(ValueError, "flags"):
            check_plan(plan, "v1")
        plan["flags"]["records"] += 1
        with self.assertRaisesRegex(ValueError, "flags"):
            check_plan(plan, "v2")
        with self.assertRaisesRegex(ValueError, "limits"):
            check_plan(dict(plan, timeout=179), "v2")

    def test_price_includes_startup(self):
        props = dict.fromkeys(
            "pairs rounds ends meetings starts peak_records alias_reads suppressed reuse diagonal".split(),
            0,
        )

        def trial(setup, search):
            return panel(
                mass="0",
                search=dict(
                    props, events=[0, 0], seeks=0, work=dict(read_bytes=search)
                ),
                prepare=dict(work=dict(read_bytes=setup)),
            )

        result = pair(trial(0, 12), trial(10, 4))
        self.assertEqual(result["bytes_fewer"], 1)
        self.assertEqual(result["total_bytes_more"], 1)
        self.assertEqual(result["total_bytes_after"], 14)

    def test_recovery_pins_last_use_and_navigation(self):
        from .role_recovery import check

        flags = dict(mask_words=2**19, owner_keys=2**20, records=2**22,
                     star=False, positions=True, retire=True)
        settings = {"TL_FIBER_GAP": "bounded", "TL_FIBER_WALK": "both",
                    "TL_SUCCINCT_CUTS": "span"}
        protocol = dict(flags=flags, settings=settings, timeout=180, os="Darwin",
                        arch="arm64")
        check("retire/a", dict(plan=json.dumps(protocol)))
        with self.assertRaisesRegex(ValueError, "flags"):
            check("defer/a", dict(plan=json.dumps(protocol)))
        with self.assertRaisesRegex(ValueError, "campaign"):
            check("retire/..", dict(plan=json.dumps(protocol)))
        flags["positions"] = False
        with self.assertRaisesRegex(ValueError, "resume"):
            check("one/a", dict(plan=json.dumps(protocol)))
