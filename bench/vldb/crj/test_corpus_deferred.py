"""Replay all seventy public attempts and exercise projection with synthetic private meters."""
import json
import unittest

import corpus_deferred as debt


ROOT = debt.RESULTS / "crj-deferred-wd"


class Deferred(unittest.TestCase):
    def setUp(self):
        self.ledger = debt.parse((ROOT / "ledger.json").read_bytes())

    def row(self, arm="defer-forward", i=0):
        return self.ledger["arms"][arm]["rows"][i]

    def reject(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            debt.report(self.ledger)

    def test_cuts_and_bags(self):
        result = debt.report(self.ledger)
        self.assertEqual(debt.encoded(result), (ROOT / "report.json").read_bytes())
        policies = result["policies"]
        self.assertEqual(sum(r["matches"] for r in policies.values()), 70)
        for arm, r in policies.items():
            self.assertEqual(r["typed_rows"], 732075)
            self.assertEqual(r["saved"], policies[r["eager"]]["events"] - r["events"])
            self.assertEqual(r["prior_opt"], 410929 if debt.eager(arm) == "paired" else 409593)
        self.assertEqual(policies["defer-reverse"]["by_query"]["c2rpqs/234"]["ratio"], "2")
        self.assertEqual(policies["defer-degree"]["counts"], 41024)

    def test_typed_drift_at_expanded_cap(self):
        self.row(i=5)["typed"][1] = "0" * 64
        self.reject("HDT mismatch")

    def test_fixed_batch_omission(self):
        self.row(i=3)["fixed_rows"] = []
        self.reject("ineligible")

    def test_order(self):
        self.ledger["arms"]["defer-reverse"]["rows"].reverse()
        self.reject("reordered")

    def test_strict_integers(self):
        self.row()["work"]["sources"] = True
        self.reject("counter")

    def test_unbalanced_debt(self):
        self.row()["work"]["deferred"] += 1
        self.reject("balance")

    def test_different_logical_prefix(self):
        self.row()["work"].update(rounds=180, events=359, seeks=359)
        self.reject("logical work")

    def test_same_work_wrong_edge_total(self):
        self.row("meeting")["work"]["edges"] -= 1
        self.reject("prefix drift")

    def test_reverse_cannot_owe_twice_on_one_source(self):
        self.row("defer-reverse")["work"].update(deferred=2, events=356, seeks=356)
        self.reject("terminal debt")

    def test_mixed_cap_needs_one_debt_free_role(self):
        # Four roots, four unit demands, four apparent savings. A terminal
        # debt at every root would require a directed cycle.
        w = dict(rows=4, sources=2, targets=2, pairs=4, rounds=4, counts=0, edges=4,
                 events=4, seeks=4, deferred=4, repaid=0)
        with self.assertRaisesRegex(ValueError, "terminal debt"):
            debt.check_work("defer-reuse", w, dict(w, edges=8, bound={"lower": 4}))

    def test_unaccounted_probes(self):
        self.row("defer-degree")["work"]["counts"] = 1
        self.reject("degree probes")

    def test_nonpublic_fields(self):
        self.row()["private"] = "must not appear"
        self.reject("unexpected record")

    def test_dispatch_crosscheck_and_redaction(self):
        arm = "defer-forward"
        attempts, dispatch = [], []
        for item in self.ledger["arms"][arm]["rows"]:
            b = dict(item["work"], v=1, strategy=arm, eligible=True, reason="eligible", inverse=False,
                     plus=item["id"] != debt.ORDER[0], predicate_known=True, fallback=False, scheduler_ns=7,
                     probe_ns=56, peak_bytes=8000, pruned_edges=0, gap_hits=0, walk_hits=0, trace_omitted=False)
            batches = [b]
            if item["fixed_rows"]:
                fixed = {k: 0 for k in b if type(b[k]) is int}
                fixed.update(v=1, rows=257)
                batches.append(dict(b, **fixed, eligible=False, reason="fixed"))
            dispatch.extend(batches)
            attempts.append(dict(id=item["id"], typed=item["typed"], status="ok", start=1, ids_ns=123,
                                 wall_ns=142, id_rows=item["typed"][0], batches=batches))

        def project():
            raw = "\n".join(map(json.dumps, attempts))
            log = "\n".join(map(json.dumps, dispatch))
            return list(debt.samples(arm, raw, log))

        self.assertEqual(project(), self.ledger["arms"][arm]["rows"])
        self.assertNotIn("_ns", json.dumps(project()))
        dispatch[0]["strategy"] = "paired"
        with self.assertRaisesRegex(ValueError, "unexpected dispatch"):
            project()
        dispatch[0]["strategy"] = arm
        dispatch.pop()
        with self.assertRaisesRegex(ValueError, "receipt disagreement"):
            project()


class SortedFences(unittest.TestCase):
    def setUp(self):
        self.root = debt.RESULTS / "crj-fences-wd"
        self.ledger = debt.parse((self.root / "ledger.json").read_bytes())

    def test_paid_prefixes(self):
        report = debt.report(self.ledger, True)
        self.assertEqual(debt.encoded(report), (self.root / "report.json").read_bytes())
        policies = report["policies"]
        self.assertEqual(sum(r["matches"] for r in policies.values()), 70)
        self.assertTrue(all(r["typed_rows"] == 732075 for r in policies.values()))
        self.assertEqual(policies["fence-degree-reverse"]["counts"], 1426)
        self.assertEqual(policies["fence-free-reverse"]["events"], 657532)
        self.assertEqual(policies["fence-degree-reverse"]["events"], 657528)

    def test_controls_cannot_be_swapped(self):
        with self.assertRaisesRegex(ValueError, "protocol"):
            debt.report(self.ledger)

    def test_count_is_charged(self):
        self.ledger["arms"]["fence-degree-forward"]["rows"][0]["work"]["counts"] = 0
        with self.assertRaisesRegex(ValueError, "fence cost"):
            debt.report(self.ledger, True)

    def test_bitmap_bound(self):
        self.ledger["arms"]["fence-free-reverse"]["rows"][5]["work"]["max_lag"] = 3
        with self.assertRaisesRegex(ValueError, "free fence budget"):
            debt.report(self.ledger, True)

    def test_cross_arm_monotonicity(self):
        records = {a: b["rows"][0]["work"] for a, b in self.ledger["arms"].items()}
        records["fence-degree-reverse"]["edges"] = records["fence-free-reverse"]["edges"] + 1
        with self.assertRaisesRegex(ValueError, "non-nested"):
            debt.nested(records)


if __name__ == "__main__":
    unittest.main()
