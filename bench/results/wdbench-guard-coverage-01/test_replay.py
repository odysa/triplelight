"""Small mutation checks and a paired-coverage counterexample. Standard library only."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r

JOINT, SESSIONS, FACTS = r.load_inputs()


class Tests(unittest.TestCase):
    def test_published(self):
        actual = r.replay(JOINT, SESSIONS, FACTS)
        self.assertEqual(r.dump(actual), (r.HERE / "summary.json").read_bytes())
        self.assertEqual(actual["assignments"], 120 + 328 + 10632)
        full = actual["panels"]["full"]
        self.assertEqual(full["positions"], 2658)
        self.assertEqual(full["paired"]["gains"], 11)
        self.assertEqual(full["paired"]["losses"], 0)
        self.assertEqual(full["selected"]["paired_gains"], 11)
        self.assertEqual(full["paired"]["all_unverified"], 16)
        for api in r.APIS:
            self.assertEqual(full[api]["common"], 1236)
            self.assertEqual(full[api]["V"]["grades"]["match"], 1247)
            self.assertEqual(sum(full[api]["transitions"].values()), 2658)

    def test_marginals_do_not_determine_pairing(self):
        miss, hit = "memory_limit", "match"
        same = [((miss, hit, miss, hit), 1, 0), ((hit, hit, hit, hit), 1, 0)]
        split = [((miss, hit, hit, hit), 1, 0), ((hit, hit, miss, hit), 1, 0)]
        for key in ("gains", "losses"):
            first, together = r.pairs(same)
            second, separated = r.pairs(split)
            self.assertEqual(first, second)
            self.assertEqual(together[key], 1)
            self.assertEqual(separated[key], 0)
            self.assertEqual(abs(separated["V_both"] - separated["N_both"]), 2)
            same, split = ([((b, a, d, c), n, t) for (a, b, c, d), n, t in cells]
                           for cells in (same, split))

    def test_consensus_without_a_reference(self):
        cells = [(("unverified",)*4, 3, 0), (("timeout",)*4, 2, 0)]
        grades = r.grades(cells, 0)
        self.assertEqual(grades["statuses"]["ok"], 3)
        self.assertEqual(grades["grades"]["match"], 0)
        self.assertEqual(grades["grades"]["unverified"], 3)
        self.assertEqual(grades["grades"]["incomplete"], 2)
        self.assertEqual(r.pairs(cells)[1]["V_both"], 0)

    def test_frequency_mutations(self):
        lines = JOINT.splitlines(keepends=True)
        for raw in [
            JOINT[:-1], JOINT + lines[-1], b"".join(lines[:-1]),
            b"".join([lines[0], lines[2], lines[1], *lines[3:]]),
            JOINT.replace(b"\t13\t-", b"\t013\t-", 1),
            JOINT.replace(b"\t13\t-", b"\t12\t-", 1),
            JOINT.replace(b"\t11\t11\n", b"\t11\t12\n", 1),
            JOINT.replace(b"\t11\t11\n", b"\t11\t10\n", 1),
            JOINT.replace(b"memory_limit", b"ok", 1),
            JOINT.replace(b"match", b"unverified", 1),
            JOINT.replace(b"memory_limit", b"timeout", 1),
            JOINT.replace(b"unverified", b"mismatch", 1),
            JOINT.replace(b"\t13\t-", b"\t13\t1", 1),
        ]:
            self.assertNotEqual(raw, JOINT)
            with self.assertRaises(ValueError):
                r.replay(raw, SESSIONS, FACTS)

    def test_resources(self):
        rows = SESSIONS.decode().splitlines()
        names = rows[0].split("\t")
        for field, value in (("segments", 2), ("byte_stops", 1), ("oom_kill", 1),
                             ("peak_mib_ceil", 12289), ("match", 12), ("matched_rows", 1),
                             ("typed_with_blanks", 14)):
            fields = rows[1].split("\t")
            fields[names.index(field)] = str(value)
            wrong = "\n".join([rows[0], "\t".join(fields), *rows[2:], ""]).encode()
            with self.assertRaises(ValueError):
                r.replay(JOINT, wrong, FACTS)
        with self.assertRaises(ValueError):
            r.replay(JOINT, SESSIONS + SESSIONS.splitlines(True)[-1], FACTS)

    def test_identity_and_diagnostics(self):
        valid = json.loads(FACTS)
        for field, value in [
            ("profile.shared_boot", False), ("profile.limits.max_rows", 100001),
            ("profile.V.TL_CRJ", "off"), ("profile.N.TL_CRJ", "meeting"),
            ("checks.flagged", 1), ("checks.full_disputes", 1), ("checks.cross_phase_disputes", 1),
            ("checks.full_repeated_counts", 1910), ("checks.cold_starts", 11),
            ("panels.full.eligible", 1249), ("selected", 0), ("diagnostic.compiled", 38),
            ("diagnostic.equal_api_traces.V", 81), ("diagnostic.V.exact_positive_controls", 1),
            ("diagnostic.V.chains.WorkLimit.work", 939524095),
            ("diagnostic.V.chains.RowLimit.out", 1),
            ("diagnostic.V.chains.RowLimit.staged_rows", 999999),
            ("diagnostic.V.chains.Complete.unverified", 3),
            ("diagnostic.V.chains.Complete.match", True),
            ("diagnostic.V.chains.Complete.out", 0),
            ("diagnostic.V.plan_occurrences.anchored-chain", 37),
            ("diagnostic.N.meeting_batches.eligible", 1),
            ("diagnostic.V.meeting_fallbacks", 1),
        ]:
            with self.subTest(field=field):
                obj = deepcopy(valid)
                target = obj
                *steps, last = field.split(".")
                for step in steps:
                    target = target[step]
                target[last] = value
                with self.assertRaises(ValueError):
                    r.replay(JOINT, SESSIONS, r.dump(obj))

    def test_impossible_plan_markers(self):
        for arm, plan in (("N", "disjoint-star"), ("N", "disjoint-loop-guards"),
                          ("N", "anchor-product"), ("V", "anchor-product")):
            with self.subTest(arm=arm, plan=plan):
                facts = json.loads(FACTS)
                data = facts["diagnostic"][arm]
                for key in ("plan_occurrences", "requests_with_plan"):
                    data[key][plan] = 1
                with self.assertRaises(ValueError):
                    r.replay(JOINT, SESSIONS, r.dump(facts))

    def test_canonical_records(self):
        for obj in [b'{"x":1,"x":1}', b'{"x":NaN}', FACTS + b" ", FACTS.replace(b"11080", b"11080.0")]:
            with self.assertRaises(ValueError):
                r.replay(JOINT, SESSIONS, obj)


if __name__ == "__main__":
    unittest.main()
