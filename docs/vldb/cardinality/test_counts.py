"""Separate raw worker counts, HTTP binding array lengths and ordinary typed completions."""
from copy import deepcopy
import unittest

from .capture import MAIN, ORDER, OUT, RESULTS, classes, http_length, load, published, validate
from .report import cohort, coverage, cross, errors, score


class Checks(unittest.TestCase):
    def test_http_count_precedes_term_checks(self):
        raw = dict(mode="http", status="oversized_rows", observed_rows=100001, bytes=300003, http_ns=11)
        self.assertEqual(http_length(raw), 100001)
        for changed in (dict(mode="ids"), dict(status="oversized_bytes"), dict(aborted=True),
                        dict(worker_exit=None), dict(bytes=1 << 26), dict(observed_rows=100000),
                        dict(http_ns=False), dict(typed=[100001, "0" * 64])):
            with self.assertRaises(ValueError):
                http_length(raw | changed)
        self.assertIsNone(http_length(dict(mode="http", status="oversized_bytes", aborted=True)))

    def test_no_hook_is_not_a_negative_observation(self):
        yes, no = dict(reason="eligible", eligible=True), dict(reason="unbound", eligible=False)
        row = classes([[], [yes], [yes, no], [no, no]])
        self.assertEqual(row["queries"], ["no_hook", "eligible", "eligible", "ineligible"])
        self.assertEqual(row["batches"], dict(eligible=2, unbound=3))

    def test_threshold_has_no_precise_count(self):
        counts = coverage([("a", "oversized_rows", 100001), ("b", "unsupported_bnode", 4)],
                          {"b": ("independent", 5)}, {"a", "b"})
        self.assertEqual(counts["no_size_reference"]["queries"], 1)
        self.assertEqual(counts["independent"], {})
        self.assertEqual(counts["conflicts"]["b"]["observed"], 4)
        self.assertEqual(counts["jena_row_threshold"], dict(consistent=1, conflicts={"b": 4}))

    def test_missing_or_conflicting_counts(self):
        empty = ["timeout", None, None, None]
        a, b = [empty] * len(ORDER), [empty] * len(ORDER)
        a[0] = ["oversized_rows", 120000, None, None]
        b[0] = b[1] = ["oversized_rows", None, None, 120001]
        matches = cross(a, b)
        self.assertEqual(matches["array_disagreement"], {ORDER[0]: [120001, 120000]})
        self.assertEqual(matches["no_id_count"], [ORDER[1]])


class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = load(OUT / "observations.json.gz")

    def test_audited_controls(self):
        packet = self.packet
        self.assertGreaterEqual(len(published(packet, RESULTS / "crj-corpus")), 5)
        report = score(packet)
        self.assertFalse(errors(report))
        self.assertEqual(report["classes"], dict(eligible=10, ineligible=230, no_hook=2418))
        base = report["jobs"][MAIN]
        self.assertEqual(base["matched"], dict(queries=1211, rows=8880047))
        self.assertEqual(base["incomplete"], 1447)
        self.assertEqual(base["ids_count_only"]["independent"]["jena_blank"], dict(queries=28, rows=532355))
        self.assertEqual(base["ids_count_only"]["independent"]["blank_526"], dict(queries=1, rows=1193507))
        self.assertEqual(base["ids_count_only"]["no_size_reference"]["queries"], 661)
        http = report["jobs"]["full-crjmain-http-base"]
        self.assertEqual(http["cross_interface"]["array_agreement"], dict(queries=116, rows=26245186))
        self.assertEqual(http["ids_count_only"]["observed"], {})
        self.assertEqual(sum(k.startswith("single_bgps/") for k in cohort(packet)), 74)

    def test_invalid_slot(self):
        bad = deepcopy(self.packet)
        rows = bad["profiles"][bad["jobs"][MAIN]["profile"]]
        rows[0][0] = "ok" if rows[0][0] != "ok" else "typed"
        with self.assertRaisesRegex(ValueError, "profile digest"):
            validate(bad)

    def test_augmented_size_agreement_leaves_status_unchanged(self):
        key = next(k for k in cohort(self.packet) if k.startswith("single_bgps/")
                   and cohort(self.packet)[k][0] == "oversized_rows")
        actual = cohort(self.packet)[key][1]
        good = score(self.packet, {key: ("new", actual)})
        disputed = score(self.packet, {key: ("new", actual + 1)})
        self.assertFalse(errors(good))
        self.assertTrue(errors(disputed))
        self.assertEqual(good["jobs"][MAIN]["incomplete"], 1447)
        self.assertEqual(disputed["jobs"][MAIN]["ids_count_only"]["conflicts"][key]["observed"], actual)
