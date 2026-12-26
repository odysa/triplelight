import unittest

from bench.vldb.wdbench import anchor_eligibility as scope, gap_audit as audit
from docs.vldb.output_limits.costs import Proof
from prepare import Case


def query(body):
    return Case("paths", 1, f"SELECT * WHERE {{ {body} }}".encode())


class Eligibility(unittest.TestCase):
    def test_hidden_and_projected_object(self):
        for body in (
            "?x1 <urn:p>/<urn:q>* <urn:t>",
            "?x1 <urn:p> ?x2 . ?x2 <urn:q>* <urn:t>",
            "?x2 ^<urn:p> ?x1 . <urn:t> ^<urn:q>* ?x2",
            "?x1 <urn:p> ?x2 . <urn:t> (^<urn:q>)* ?x2",
        ):
            with self.subTest(body=body):
                atoms = list(scope.steps(query(body)))
                self.assertEqual(scope.projected(atoms), (b"<urn:p>", (b"<urn:q>", b"<urn:t>")))

    def test_declines_nearby_shapes(self):
        for body in (
            "?x1 <urn:p>/<urn:q>+ <urn:t>",
            "?x1 <urn:p>/<urn:q>? <urn:t>",
            "?x1 <urn:p>/(<urn:q>|<urn:r>)* <urn:t>",
            "?x1 <urn:p>/<urn:q>* ?x2",
            "?x1 ^<urn:p>/<urn:q>* <urn:t>",
            "?x1 <urn:p>/^<urn:q>* <urn:t>",
            "<urn:s> <urn:p>/<urn:q>* <urn:t>",
            "?x1 <urn:p>/<urn:q>/<urn:r>* <urn:t>",
            "?x1 ?x3 ?x2 . ?x2 <urn:q>* <urn:t>",
            "?x1 <urn:p> ?x1 . ?x1 <urn:q>* <urn:t>",
            "?x1 <urn:p> ?x2 . ?x1 <urn:q>* <urn:t>",
            "?x2 <urn:q>* <urn:t> . ?x1 <urn:p> ?x2",
        ):
            with self.subTest(body=body):
                self.assertIsNone(scope.projected(list(scope.steps(query(body)))))

    def test_discovery_requires_node_and_edge_budgets(self):
        self.assertEqual(scope.discovery(63, 4, None), "too_few_edges")
        self.assertEqual(scope.discovery(64, 4, None), "must_finish")
        self.assertEqual(scope.discovery(64, 5, None), "must_stop")
        self.assertEqual(scope.discovery(64, None, 4), "unknown")
        self.assertEqual(scope.discovery(64, None, 3), "must_finish")
        self.assertEqual(scope.discovery(128, 8, 8), "must_finish")
        self.assertEqual(scope.discovery(144, 9, 8), "unknown")
        self.assertEqual(scope.discovery(1 << 30, None, (1 << 18) + 1), "must_stop")
        self.assertEqual(scope.discovery(None, 5, None), "unknown")
        with self.assertRaises(ValueError):
            scope.discovery(64, 1, 2)

    def test_never_infer_a_match_from_size(self):
        case = query("?x1 <urn:p>/<urn:q>* <urn:t>")
        with self.assertRaisesRegex(ValueError, "delivery partition"):
            scope.summarize([case], {case.key: Proof("exact", 0, False)}, {case.key: ("timeout",)})


class IndependentResults(unittest.TestCase):
    def test_zero_requires_the_right_projection(self):
        case = query("?x1 <urn:p> ?x2")

        def oracle(n):
            return audit.empty_oracle([case], {}, {case.key: n})["additions"]

        answer = oracle(0)
        self.assertEqual(oracle(1), {})
        self.assertEqual(audit.empty_oracle([case], {}, {})["additions"], {})
        for bad in (None, False, -1, 0.0):
            with self.assertRaises(ValueError):
                oracle(bad)
        changed = query("?x1 <urn:p> ?x3")
        with self.assertRaisesRegex(ValueError, "empty projection mismatch"):
            audit.empty_oracle([changed], {case.key: ("known", answer[case.key])}, {case.key: 0})

    def test_public_schedules_and_packed_diagnostic(self):
        data = audit.parse((audit.rescore.RESULTS / "wd-output-limits/coverage.json").read_bytes())
        states = audit.schedules(None)
        ordinary, proofs, blanks, subject = audit.independent(list(states))
        extra = data["empty_oracle"]["additions"]
        self.assertEqual({k for k, n in subject.items() if not n and k not in ordinary}, set(extra))
        self.assertEqual(sum(v[0] == 0 for _, v in ordinary.values()), data["empty_oracle"]["ordinary_controls"])
        self.assertEqual(len(ordinary | extra), data["ordinary_with_empty_oracle"])
        self.assertEqual(audit.residual(states, proofs, blanks, ordinary, extra), data["full_schedule_gaps"])
        self.assertEqual(audit.diagnostic(ordinary, extra, proofs, blanks), data["packed_diagnostic"])
        (key,) = extra
        self.assertEqual(states[key], ("unsupported/memory_limit",) * 10)
        with self.assertRaisesRegex(ValueError, "bag disagreement"):
            audit.diagnostic(ordinary, {key: [0, "0" * 64]}, proofs, blanks)
        scope_report = data["projected_reverse_star"]
        self.assertTrue(set(scope_report["memory_limit_all_schedules"]) <= set(scope_report["must_stop"]))
        for case in scope_report["must_stop"]:
            self.assertGreater(proofs[case].floor(), audit.ROWS)
            self.assertNotIn("verified_match", states[case])


if __name__ == "__main__":
    unittest.main()
