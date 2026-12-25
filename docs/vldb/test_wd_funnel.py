"""Small path fixtures and offline integrity checks for the WDBench funnel."""

from collections import Counter
import csv
import json
import unittest

from . import wd_funnel as funnel, wd_paths
from .full_logs import Attempt
from prepare import Case


def sites(body):
    query = b"SELECT * WHERE { " + body + b" }"
    return list(wd_paths.sites(Case("c2rpqs", 1, query)))


class Syntax(unittest.TestCase):
    def test_operator_tree_and_label_identity(self):
        examples = {
            b"<a:p>/<a:p>*": "p/p*",
            b"<a:p>/<a:q>+": "p/q+",
            b"^<a:p>+": "^p+",
            b"(^<a:p>)+": "(^p)+",
            b"(<a:p>|<a:q>)+": "(p|q)+",
            b"<a:p>/(<a:q>/<a:r>)": "p/(q/r)",
            b"<a:p>|!<a:q>": "p|!q",
        }
        for expression, expected in examples.items():
            with self.subTest(expected=expected):
                (row,) = sites(b"?x1 " + expression + b" ?x2")
                self.assertEqual(row["shape"], expected)
                self.assertNotIn("a:", str(row))
        with self.assertRaises(ValueError):
            sites(b"?x1 (<a:p>|<a:q> ?x2")

    def test_written_order_and_predicate_variables(self):
        rows = sites(b"?x1 <a:p>* ?x1 . <a:a> ?x2 <a:b> . ?x2 <a:q>+ ?x3 . ?x3 <a:p>? <a:b>")
        self.assertEqual([r["atom"] for r in rows], [1, 3, 4])
        self.assertEqual([r["demand"] for r in rows], ["diagonal", "single_bound", "dual_bound"])
        self.assertEqual((rows[-1]["subject"], rows[-1]["object"]), ("bound", "fixed"))
        self.assertEqual(rows[-1]["prefix_product"], "-")
        (row,) = sites(b"?x1 <a:p>* ?x2 . ?x1 <a:q> ?x2")
        self.assertEqual(row["demand"], "unbound")

    def test_products_preserve_correlation(self):
        for prefix, expected in (
            (b"?x1 <a:p> <a:z> . ?x2 <a:q> <a:z>", "independent"),
            (b"?x1 <a:p> ?x3 . ?x2 <a:q> ?x3", "by_key"),
            (b"?x1 <a:p> ?x3 . ?x2 <a:q> ?x3 . ?x1 <a:t> ?x2", "coupled"),
        ):
            (row,) = sites(prefix + b" . ?x1 <a:r>+ ?x2")
            self.assertEqual((row["demand"], row["prefix_product"]), ("dual_bound", expected))
        anchored = sites(b"?x1 <a:p>/<a:q>* <a:a> . ?x2 <a:p>/<a:q>* <a:b>")
        self.assertEqual([r["anchor_product"] for r in anchored], [1, 1])


class Receipts(unittest.TestCase):
    def test_only_complete_comparable_bags_can_match(self):
        bag = [2, "a"]
        raw = [
            bag,
            [2, "b"],
            bag,
            "oversized_rows",
            "oversized_bytes",
            "memory_limit",
            "unsupported_bnode",
            "timeout",
            "worker_oom",
            "transport_error",
            bag,
        ]
        keys = [str(i) for i in range(len(raw) - 1)] + [funnel.rescore_full.BLANK]
        rows = {k: {} for k in keys}
        refs = {k: ("jena", bag) for k in ("0", "1", "3")}
        identity = dict(ordinary={"jena": 3}, blank_526={"rows": 2})
        attempts = [
            Attempt(k, v, 2, 1, 1 if isinstance(v, list) else None) for k, v in zip(keys, raw, strict=True)
        ]
        result = funnel.add_schedule(rows, "arm", attempts, refs, identity)
        self.assertEqual(
            [r["arm"] for r in rows.values()],
            [
                "verified_match",
                "mismatch",
                "no_reference",
                "unsupported/oversized_rows",
                "unsupported/oversized_bytes",
                "unsupported/memory_limit",
                "unsupported/unsupported_bnode",
                "timeout",
                "oom/worker_oom",
                "error/transport_error",
                "mismatch",
            ],
        )
        self.assertEqual(sum(result["status"].values()), len(raw))
        with self.assertRaisesRegex(ValueError, "reordered"):
            funnel.add_schedule(rows, "other", attempts[::-1], refs, identity)

    def test_public_replay(self):
        data = funnel.replay()
        for name, raw in data.items():
            self.assertTrue((funnel.ROOT / name).read_bytes() == raw, name)
        report = json.loads(data["summary.json"])
        self.assertEqual(len(report["runs"]), 10)
        for arm in report["runs"].values():
            self.assertEqual(sum(arm["status"].values()), 2658)
            self.assertEqual(arm["status"]["mismatch"] + arm["status"]["no_reference"], 0)
        rows = list(csv.DictReader(data["sites.tsv"].decode().splitlines(), delimiter="\t"))
        self.assertEqual(Counter(row["case"].split("/")[0] for row in rows), {"paths": 660, "c2rpqs": 648})
        self.assertEqual(len({r["case"] for r in rows}), 1199)
        self.assertEqual(len({r["shape"] for r in rows}), 73)
        self.assertEqual(report["observer"]["eligible/p+"], 9)
        self.assertEqual(report["observer"]["eligible/p*"], 1)
