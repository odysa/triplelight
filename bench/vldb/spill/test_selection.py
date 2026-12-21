"""Frozen envelopes and malformed worker responses, independent of the graph."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
import json
import subprocess
import sys
from types import SimpleNamespace
import unittest

from bench.vldb.wdbench.prepare import Case

from . import driver, publication, receipt
from .selection import (
    MODES, QUOTAS, ROOT, STORE, Pair, choose, digest, matrix, project_orders,
    references, signature,
)


def fixture(number, lengths, count=1):
    subject = f"?x{number}"
    text = f"SELECT * WHERE {{ {subject} <urn:p> <urn:o> . {subject} <urn:q> <urn:v> }}"
    return Pair(Case("fixture", number, text.encode()), (count, "1"*64), lengths)


def frame(size, count=1, body=b"", binding=2):
    header = f"ok {count} {size} 1 {binding} 3" + " 0"*len(receipt.FIELDS) + "\n"
    return SimpleNamespace(stdout=BytesIO(header.encode()+body), stdin=BytesIO())


class Registry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = json.loads((ROOT/"runtime-accounting/stream/real-plan.json").read_bytes())
        receipt.check_plan(cls.plan)

    def test_design(self):
        design = matrix()
        self.assertEqual(len(set(design)), 544)
        self.assertEqual(signature(design), "6b6ab25dd9046f4ce2243889e16a7de6829cb15cff17c3ad48477451d5cba222")
        self.assertEqual(Counter((variant, pressure) for _, variant, _, _, _, pressure in design), {
            ("original", "auto"): 96, ("right_small", "auto"): 192,
            ("right_large", "auto"): 192, ("right_small", "force"): 32,
            ("right_large", "force"): 32,
        })
        self.assertEqual({label[2] for label in design}, set(MODES))
        self.assertEqual({label[3] for label in design}, set(QUOTAS))
        self.assertEqual(sum(self.plan["pairs"]["denominators"].values()), 52)
        self.assertEqual(self.plan["pairs"]["preflight"]["counts"],
                         dict(refused_without_write=96, no_write=240, excluded=96, wrote=112))
        first, second, _ = references()
        self.assertEqual((len(first), len(second)), (2658, 2658))
        earlier = self.plan["historical"]
        self.assertEqual((earlier["arq_matched"], earlier["shared_memory_limits"]), (1065, 750))
        self.assertEqual(earlier["arq_on_memory_limits"], {
            "oversized_rows": 336, "oversized_bytes": 334, "timeout": 30, "client_timeout": 50,
        })
        for name in ("original", "answer"):
            changed = deepcopy(self.plan)
            changed["pairs"]["selected"]["small"][name] = changed["pairs"]["selected"]["empty"][name]
            with self.assertRaises(ValueError):
                receipt.check_plan(changed)

    def test_strata_boundaries_and_exact_ties(self):
        self.assertEqual(fixture(1, (500001, 0), 0).group, "large_input")
        self.assertEqual(fixture(1, (500000, 0), 0).group, "empty_input")
        self.assertEqual(fixture(1, (1, 8192)).group, "small")
        self.assertEqual(fixture(1, (1, 8193)).group, "active")
        tied = [fixture(1, (20, 10000)), fixture(2, (20000, 40))]
        pool = [*tied, fixture(3, (15000, 10000)), fixture(4, (20, 2500)),
                fixture(5, (10, 3000)), fixture(6, (12, 900), 0), fixture(7, (1, 90), 0)]
        a = choose(pool)
        self.assertEqual(a, choose(pool[::-1]))
        self.assertEqual(a["skew"].stamp, min(item.stamp for item in tied))
        self.assertEqual([a[key].case.number for key in ("balanced", "small", "empty")], [3, 4, 7])
        for row in (fixture(8, (3, 3)), fixture(8, (1, 5)), fixture(8, (10, 1))):
            left, right = project_orders(row.case)
            self.assertEqual(row.query("original"), row.case.query)
            self.assertEqual(row.query("right_large"), left if row.lengths[0] <= row.lengths[1] else right)
            self.assertNotEqual(row.query("right_small"), row.query("right_large"))
            self.assertEqual(row.case.variables, Case("fixture", 9, left).variables)

    def test_wire_rejects_truncation_and_repeated_keys(self):
        body = b'{"head":{"vars":["x"]},"results":{"bindings":[{"x":{"type":"uri","value":"urn:k"}}]}}'
        ticket = matrix()[0]
        raw = frame(len(body), body=body)
        sample = driver.receive(raw, ticket, b"SELECT", {"x"})
        self.assertEqual((sample["rows"], sample["validation"]), (1, "ok"))
        self.assertEqual(sample["query_sha256"], digest(b"SELECT"))
        corrupt = body.replace(b'"vars":', b'"vars":[],"vars":')
        self.assertEqual(driver.receive(frame(len(corrupt), body=corrupt), ticket, b"SELECT",
                                        {"x"})["validation"], "invalid_answer")
        for bad in (frame(len(body)), frame(0), frame(1 << 32)):
            with self.assertRaises(ValueError):
                driver.receive(bad, ticket, b"SELECT", {"x"})
        for header in (b"", b"ok 1 0 0 - 0\n", b"unknown 0 0 1 - 3" + b" 0"*len(receipt.FIELDS)+b"\n"):
            with self.assertRaises(ValueError):
                receipt.parse(header)

    def test_process_totals_belong_to_one_child(self):
        child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.readline()"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        usage = driver.reap(child)
        self.assertEqual((child.returncode, usage["workers"]), (0, 1))
        self.assertGreater(usage["maxrss"], 0)
        self.assertGreaterEqual(usage["minflt"], 0)
        self.assertGreaterEqual(usage["majflt"], 0)
        self.assertEqual((receipt.rss_unit("Darwin"), receipt.rss_unit("Linux")), ("bytes", "KiB"))

    def test_pooling_suppression_and_live_inputs(self):
        subjects = {k: fixture(i, (1000, 2300)) for i, k in enumerate(("small", "balanced", "skew"))}
        rows = []
        for name in subjects:
            report = dict.fromkeys(receipt.FIELDS, 0)
            report.update(peak_reserved_bytes=70001, spill_bytes=32, materialized_rows=3400)
            rows.append(dict(label=[name, "right_large", "ids", 1, "stream", "auto"], ledger=report,
                             status="ok", rows=10, wall_ns=4, encoded_ns=3, binding_ns=2, query_ns=1))
        self.assertIsNone(publication.rounded(rows[:2], "peak_reserved_bytes"))
        self.assertEqual(publication.rounded(rows, "peak_reserved_bytes"), [196608, 262144])
        self.assertEqual(publication.rounded(rows, "aborted_spill_bytes"), [0, 1])
        self.assertEqual(publication.cell(rows, subjects)["ledger_peak_below_inputs"], 3)
        self.assertEqual(publication.clock(rows[:2], "query"), {"n": 2})
        self.assertIn("p99", publication.clock(rows, "query"))

    def test_every_sample_is_checked(self):
        meta = dict(plan_sha256=signature(self.plan), binary_sha256="1"*64,
                    revision="a"*40, driver="b"*40, store_sha256=STORE, started_ns=1,
                    cache_mib=1024, host="shared", system="test", machine="test")
        history = dict(metadata=meta, samples=[], close=dict(status="complete", store_sha256=STORE, exit=0))
        history["process"] = dict(workers=1, startup_ns=1, shutdown_ns=1, session_ns=10_000,
                                  maxrss=2, rss_unit="native", minflt=0, majflt=0)
        for index, label in enumerate(matrix()):
            role, variant, *_ = label
            chosen = self.plan["pairs"]["selected"][role]
            rows = chosen["answer"][0]
            history["samples"].append(dict(label=list(label), status="ok", opening=f"{index:064x}",
                query_sha256=chosen["variants"][variant], rows=rows, size=1, query_ns=1,
                binding_ns=2 if rows else None, encoded_ns=3, wall_ns=4, validation="ok",
                typed=chosen["answer"].copy(), ledger=dict.fromkeys(receipt.FIELDS, 0)))
        result = publication.derive(self.plan, history, {})
        self.assertEqual((len(result["attempts"]), len(result["cells"])), (544, 20))
        self.assertFalse(result["matches_preflight"])
        publication.open_capture(self.plan, result, history)
        tampered = deepcopy(history)
        tampered["samples"][0]["ledger"]["admitted_bytes"] += 1
        with self.assertRaises(ValueError):
            publication.open_capture(self.plan, result, tampered)
        self.assertEqual(sum(item["common"] for item in result["versus_legacy"].values()), 384)
        self.assertNotIn('"opening"', json.dumps(result))
        self.assertNotIn('"ledger"', json.dumps(result))
        for field in ("attempts", "cells"):
            changed = deepcopy(result)
            if field == "attempts":
                changed[field].pop()
            else:
                changed[field].popitem()
            with self.assertRaises(ValueError):
                publication.verify(self.plan, changed)
        original = history["samples"][-1]
        for name, value in (("wall_ns", 1), ("typed", [0, "3"*64]), ("label", []),
                            ("query_sha256", "0"*64), ("binding_ns", 0)):
            with self.assertRaises(ValueError):
                receipt.check_sample(self.plan, matrix()[-1], dict(original, **{name: value}))
        for name in ("reserved_bytes", "live_spill_bytes", "saturated", "cleanup_failures",
                     "peak_reserved_bytes", "spill_rewinds", "spill_price_certificates"):
            with self.assertRaises(ValueError):
                receipt.check_ledger(dict(original["ledger"], **{name: 1}), 0, "observed")
        history["samples"].pop()
        with self.assertRaises(ValueError):
            receipt.check(self.plan, history)
