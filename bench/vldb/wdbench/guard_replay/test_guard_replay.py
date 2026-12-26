"""Tamper tests for the public projection. No private files or engines are needed."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

if __package__:
    from . import verify
else:
    import verify


class Guards(unittest.TestCase):
    def setUp(self):
        self.data = verify.load(verify.ROOT / "evidence.json")
        self.joint = self.data["builds"]["J71"]["runs"]
        self.both = self.joint["ids/both"]["observations"]

    def test_registered_panel_and_all_contrasts(self):
        registration = Path(__file__).resolve().parents[1] / "paired_cases/reference-limits.json"
        self.assertEqual(sha256(registration.read_bytes()).hexdigest(), self.data["controls"]["case_list_sha256"])
        self.assertEqual(list(json.loads(registration.read_bytes())["query_sha256"]), verify.CASES)
        out = verify.replay(self.data)
        self.assertTrue(out["interfaces_equal"])
        for name, hits, failed, matches in (("W5", 56, 32, [6, 7, 7, 8]), ("J71", 80, 8, [9, 10, 10, 11])):
            build = out["builds"][name]
            self.assertEqual((build["matches"], build["memory_limits"]), (hits, failed))
            self.assertEqual(list(build["matched_per_interface"].values()), matches)
            pairs = build["contrasts"]
            self.assertEqual(len(pairs), 6)
            self.assertEqual(pairs["off to both"]["gained"], list(verify.EMPTY_PROOFS))
            self.assertEqual(pairs["star to loop"]["lost"], ["multiple_bgps/171"])
            self.assertEqual(pairs["star to loop"]["gained"], ["multiple_bgps/139"])
        self.assertEqual(len(out["W5_to_J71"]), 4)
        for contrast in out["W5_to_J71"].values():
            self.assertEqual(contrast["gained"], list(verify.ADDITIONAL))
        self.assertEqual(out["observed"]["multiple_bgps/171"]["counters"], {"out": 0})
        self.assertEqual(out["observed"]["multiple_bgps/139"]["counters"]["loop_examined"], 2807145)
        self.assertEqual(out["observed"]["c2rpqs/176"]["counters"]["cells"], 9072)
        self.assertNotIn("c2rpqs/217", out["observed"])

    def test_build_and_input_pins(self):
        for mutate in (lambda d: d["controls"].update(crj_select="bound"),
                       lambda d: d["builds"]["W5"]["runs"]["http/both"]["files"].update(**{"samples.jsonl": "0"*64}),
                       lambda d: d["builds"]["J71"]["binaries"].update(ids="1"*64),
                       lambda d: d["builds"]["W5"]["runs"].pop("ids/star"),
                       lambda d: d.update(same_boot=False)):
            altered = deepcopy(self.data)
            mutate(altered)
            with self.assertRaises(ValueError):
                verify.replay(altered)

    def test_omitted_failed_slot_and_reordered_case(self):
        slots = self.joint["http/off"]["observations"]
        first = slots.pop("multiple_bgps/171")
        self.assertEqual(first[:2], ["memory_limit", None])
        with self.assertRaisesRegex(ValueError, "ordered panel"):
            verify.replay(self.data)
        slots["multiple_bgps/171"] = first
        with self.assertRaisesRegex(ValueError, "ordered panel"):
            verify.replay(self.data)

    def test_typed_shape_failure_and_opposite_policy(self):
        failed = self.joint["http/off"]["observations"]["multiple_bgps/171"]
        old = self.both["multiple_bgps/171"]
        for bad in (failed, ["ok", [0, "0"*64, 0], old[2]], ["ok", [0, old[1][1], 1], old[2]],
                    ["memory_limit", old[1], old[2]], ["timeout", None, old[2]],
                    ["ok", old[1], self.both["multiple_bgps/139"][2]]):
            self.both["multiple_bgps/171"] = bad
            with self.assertRaises(ValueError):
                verify.replay(self.data)

    def test_rehashing_a_false_marker_cannot_certify_work(self):
        for key, invalid in (("multiple_bgps/171", dict(out=1)), ("multiple_bgps/171", dict(seeks=2)),
                             ("multiple_bgps/139", dict(loop_loaded=1)), ("multiple_bgps/139", dict(loop_seeks=1)),
                             ("c2rpqs/462", dict(work=1)), ("paths/128", dict(staged_rows=275)),
                             ("c2rpqs/176", dict(passes=1)), ("c2rpqs/176", dict(witnesses=False))):
            altered = deepcopy(self.data)
            entry = altered["builds"]["J71"]["runs"]["ids/both"]["observations"][key]
            trace = deepcopy(altered["traces"][entry[2]])
            trace["physical"][0]["counters"].update(invalid)
            entry[2] = verify.signature(trace)
            altered["traces"][entry[2]] = trace
            with self.subTest(key=key, invalid=invalid), self.assertRaises(ValueError):
                verify.replay(altered)

    def test_legacy_chain_plan_is_insufficient(self):
        self.both["c2rpqs/462"][2] = self.both["c2rpqs/217"][2]
        with self.assertRaisesRegex(ValueError, "wrong cross-build"):
            verify.replay(self.data)

    def test_missing_or_unbound_marker(self):
        pin = self.both["multiple_bgps/139"][2]
        trace = self.data["traces"].pop(pin)
        with self.assertRaisesRegex(ValueError, "missing trace"):
            verify.replay(self.data)
        self.data["traces"][pin] = dict(trace, physical=[])
        with self.assertRaisesRegex(ValueError, "trace digest"):
            verify.replay(self.data)


if __name__ == "__main__":
    unittest.main()
