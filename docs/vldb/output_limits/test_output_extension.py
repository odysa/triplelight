"""Promotion keeps thresholds, numeric equality and native confirmation separate."""

from collections import Counter
import unittest

from . import archived, costs, output_extension as extension, reference, union


class Extension(unittest.TestCase):
    def setUp(self):
        self.n = n = costs.ROWS + 1
        keys = list("abcdefg")
        self.widths = {k: costs.Width(30, 32, 24) for k in keys}
        batches = {"prior": {"a": 0, "b": n}}
        threshold = {"c"}
        baseline, _ = reference.reconcile(keys, batches, threshold)
        probes = {"d": archived.Witness(n + 2, True, "refusal"),
                  "e": archived.Witness(n + 3, False, "control")}
        self.sources = archived.Sources(keys, batches, threshold, set(), baseline, probes, {})
        self.lower = Counter(c=n + 1)

    def promote(self, values, *, tag="hdt", keys=None):
        return extension.append(self.sources, self.lower, tag, self.sources.keys if keys is None else keys, values,
                                "before", "receipt")

    def test_invalid_or_contradictory_sizes_stop_publication(self):
        n = self.n
        for values in (dict(a=False), dict(f=-1), dict(f=1.0), dict(z=0),
                       dict(a=1), dict(b=n-1), dict(c=n-1), dict(c=n),
                       dict(d=n+3), dict(d=n), dict(e=n+2)):
            with self.assertRaises(ValueError, msg=str(values)):
                self.promote(values)
        for tag, keys in (("prior", "abc"), ("hdt", "abcda"), ("hdt", "xyz"), ("hdt", "ab")):
            with self.assertRaises(ValueError):
                self.promote(dict(c=n+1), tag=tag, keys=list(keys))

    def test_one_witness_per_original_preserves_misses_and_wide_counts(self):
        n = self.n
        values = dict(a=0, b=n, c=n+1, d=n+2, e=1 << 86, f=n+3)
        current = self.promote(values)
        self.assertNotIn("hdt", self.sources.batches)
        evidence = current.evidence["hdt"]
        self.assertEqual((evidence["assigned"], evidence["examined"]), (7, 6))
        self.assertEqual(evidence["prior"], dict(exact=2, threshold=1, unknown=3))
        self.assertEqual(evidence["outcomes"], dict(empty=1, above=5))
        self.assertEqual(evidence["cross"]["unresolved_missing"], 1)
        proofs, labels = extension.known(current)
        self.assertEqual(union.coverage(labels, set())["independent_excluded"], 5)
        result = extension.floors(current.keys, current, self.lower, self.widths, proofs)
        self.assertEqual(result["exact"]["rows"], sum(values.values()))
        self.assertEqual(result["exact"]["row_cap"], 5)
        self.assertEqual(result["with_snapshot"], result["exact"])
        self.assertEqual(result["unresolved"], 1)
        before, _ = extension.known(self.sources)
        prior = extension.floors(current.keys, self.sources, self.lower, self.widths, before)
        self.assertEqual(prior["exact"]["rows"], n)
        self.assertEqual(prior["threshold"]["rows"], n+1)
        self.assertEqual(prior["with_snapshot"]["row_cap"], 4)
        self.assertEqual(prior["unresolved"], 4)


class Subject(unittest.TestCase):
    def test_strict_subject_gate_and_joint_denominators(self):
        from . import columns, subject_union
        from audit_pack import parse
        from prepare import digest

        lengths = subject_union.register()
        self.assertEqual((len(lengths), sum(n == 0 for n in lengths.values())), (1148, 66))
        self.assertEqual(max(n.bit_length() for n in lengths.values()), 93)
        path = columns.SYNTAX.with_name("subject.json")
        raw = path.read_bytes()
        self.assertEqual(digest(raw), "fa7dbefcf743fcba75965ac2445819429d071f115de6a9ece08b9252bc99b202")
        summary = parse(raw)
        previous = parse(path.with_name("injection.json").read_bytes())
        stage = summary["evidence"]["subject"]
        self.assertEqual(stage["parent"], extension.INJECTION)
        self.assertEqual(stage["receipt"]["strict_refusals"], 2)
        self.assertEqual(stage["receipt"]["subject_controls"], 6)
        self.assertEqual((stage["assigned"], stage["examined"]), (1459, 1148))
        self.assertEqual(stage["outcomes"], dict(above=715, empty=66, positive=367))
        self.assertEqual(stage["prior"], dict(exact=432, threshold=549, unknown=167))
        self.assertEqual(sum(stage["cross"].values()), 1459)
        before = previous["corpus"]
        now = summary["corpus"]
        overlap = stage["cross"]
        self.assertEqual(now["independent_excluded"],
                         before["independent_excluded"] + overlap["control_above"]
                         + overlap["refusal_above"] + overlap["unresolved_above"])
        self.assertEqual(now["combined_excluded"], before["combined_excluded"] + overlap["unresolved_above"])
        self.assertEqual(now["assigned"], 2658)
        self.assertFalse(summary["agreement"]["conflicts"])
        for tag, job in summary["attempts"].items():
            self.assertEqual(job["archive_sha256"], previous["attempts"][tag]["archive_sha256"])
            self.assertFalse(job["disputes"])
            self.assertEqual(job["native"].get("mismatch", 0), 0)
            if tag.endswith("-meeting"):
                self.assertEqual(job["statuses"]["memory_limit"],
                                 dict(prior=344, independent_update=211, refusal=34, unresolved=154, within_rows=8,
                                      blank=1))
        overall = summary["delivery"]["all"]
        for field in ("exact", "threshold", "with_snapshot"):
            total = Counter()
            for key, prices in summary["delivery"].items():
                if key != "all":
                    total.update(prices[field])
            self.assertEqual(total, overall[field])
            self.assertEqual(total["json_only"], 0)
            self.assertEqual(total["buffer_only"], 0)
