"""Independent tiny graph evaluation and negative controls for the contact ledger."""
from collections import defaultdict
import copy
import gzip
import json
from pathlib import Path
import unittest

from contact_demo import CASES, check_contact, expected, graph, validate
from contact_report import published


def closure(lines):
    """Evaluate the two independent endpoint factors and nonempty path as bags."""
    postings = defaultdict(set)
    for line in lines:
        s, p, t, dot = line.split()
        if dot != "." or t in postings[s, p]:
            raise ValueError("invalid or duplicate triple")
        postings[s, p].add(t)
    sources = [s for (s, p), ys in postings.items() if p == "<urn:k>" and "<urn:A>" in ys]
    total = 0
    for s in sources:
        reached, todo = set(), list(postings[s, "<urn:edge>"])
        while todo:
            t = todo.pop()
            if t in reached:
                continue
            reached.add(t)
            todo.extend(postings[t, "<urn:edge>"] - reached)
        count = sum(len(postings[t, "<urn:tag>"]) for t in reached if "<urn:B>" in postings[t, "<urn:k>"])
        total += len(postings[s, "<urn:owner>"]) * count
    return total


class ContactCases(unittest.TestCase):
    def test_registered_small_queries_match_independent_bag_evaluation(self):
        for name, (_, m, n) in CASES.items():
            if max(m, n) <= 256:
                with self.subTest(name=name):
                    self.assertEqual(closure(graph(name)), expected(name))

    def test_overlapping_hub_requires_a_nonempty_return(self):
        self.assertEqual(expected("billion-cell"), 6 * (32768 ** 2 - 1))
        graph_lines = list(graph("one-cell"))
        graph_lines.append("<urn:h> <urn:edge> <urn:h> .")
        self.assertEqual(closure(graph_lines), expected("one-cell") + 6)


class ContactReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ledger = Path(__file__).resolve().parents[2] / "results/crj-contact/ledger.json.gz"
        cls.data = json.loads(gzip.decompress(ledger.read_bytes()))

    def test_no_surface_or_attempt_may_disappear(self):
        partial = dict(self.data, rows=self.data["rows"][:-1])
        with self.assertRaisesRegex(ValueError, "attempt set"):
            validate(partial)

    def test_failed_attempt_is_preserved_and_invalidates_published_totals(self):
        rows = self.data["rows"].copy()
        rows[0] = dict(rows[0], status="client_timeout")
        changed = dict(self.data, rows=rows)
        self.assertEqual(validate(changed)["statuses"], {"client_timeout": 1, "ok": 759})
        with self.assertRaisesRegex(ValueError, "published run"):
            published(changed)

    def test_wrong_worker_source_is_rejected(self):
        changed = dict(self.data, meta=dict(self.data["meta"], source="0" * 40))
        with self.assertRaisesRegex(ValueError, "worker source"):
            published(changed)

    def test_order_and_numeric_type_must_match(self):
        rows = self.data["rows"].copy()
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaisesRegex(ValueError, "attempt set"):
            validate(dict(self.data, rows=rows))
        rows = self.data["rows"].copy()
        rows[0] = dict(rows[0], cell=dict(rows[0]["cell"], datatype="urn:integer"))
        with self.assertRaisesRegex(ValueError, "typed answer"):
            validate(dict(self.data, rows=rows))

    def test_only_one_negative_cycle_is_explicit(self):
        row = next(r for r in self.data["rows"] if r["name"] == "billion-cell" and r["status"] == "ok")
        log, factors = row["dispatch"][0], row["factors"][0]
        check_contact(row, log, factors)
        for key in ("pairs", "contact_matched", "contact_redeemed", "events", "contact_index_bytes"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_contact(row, dict(log, **{key: int(key == "contact_redeemed")}), factors)

    def test_projection_cannot_change_a_logical_prefix(self):
        changed = copy.deepcopy(self.data)
        row = next(r for r in changed["rows"] if r["frame"] == "project-carry" and r["status"] == "ok")
        row["dispatch"][0]["demand_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "logical work"):
            validate(changed)
