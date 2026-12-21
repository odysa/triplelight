"""Recheck historical row ceilings without a graph. Synthetic rows also test the byte floors."""

from itertools import combinations, product
import json
import unittest

from ..full_logs import Attempt
from . import bridge, columns, costs, reference, report
from audit_pack import ordered, parse
from prepare import digest
from run import ISOLATED_BNODES, check_body


def lower(n, threshold=False):
    return costs.Proof("test", n, threshold)


class Widths(unittest.TestCase):
    def test_optional_presence_and_paths(self):
        query = (b"SELECT * WHERE { { ?x1 ?x2 ?x3 . OPTIONAL { ?x4 <http://a/b> ?x5 . "
                 b"OPTIONAL { ?x5 ?x6 ?x7 . } } } ?x4 (^<http://a/b>|<http://a/b>)* ?x2 . }")
        self.assertEqual(columns.classify(query), columns.Columns(tuple(f"x{i}" for i in range(1, 8)),
                                                                 ("x1", "x2", "x3", "x4")))
        for invalid in (b"SELECT * WHERE { ?x1 } FILTER", b"SELECT * WHERE { OPTIONAL ?x1 }",
                        b"SELECT * WHERE { { }", b"SELECT * WHERE { } { }", b"ASK { }"):
            with self.assertRaises(ValueError):
                columns.classify(invalid)

    def test_minimal_body(self):
        # Empty URI text prices a lower envelope. No RDF graph or actual empty URI is assumed.
        for size in range(5):
            names = ("x1", "x2", "x10", "x19")[:size]
            for k in range(size + 1):
                for mandatory in combinations(names, k):
                    width = costs.width(columns.Columns(names, mandatory))
                    for n in (0, 1, 2, 13):
                        binding = {name: dict(type="uri", value="") for name in mandatory}
                        body = dict(head=dict(vars=names), results=dict(bindings=[binding] * n))
                        price = width.price(n)
                        self.assertEqual(price["json_bytes"], len(json.dumps(body, separators=(",", ":"))))
                        self.assertEqual(price["buffer_bytes"], n * (24 + 8 * size))
        with self.assertRaises(ValueError):
            costs.width(columns.Columns(("x1",), ("x2",)))

    def test_strict_caps_and_zero(self):
        width = costs.Width(0, costs.JSON - 1, costs.BUFFER)
        for n in (1, 2):
            price = width.price(n)
            self.assertEqual((price["json_only"], price["buffer_cap"]), (n - 1, n - 1))
        for bad in (-1, True, 1.5):
            with self.assertRaises(ValueError):
                width.price(bad)
        blank = costs.width(columns.Columns((), ()))
        for n in (0, costs.ROWS - 1, costs.ROWS, costs.ROWS + 1, 1 << 64):
            price = blank.price(n)
            self.assertEqual(price["row_cap"], int(n > costs.ROWS))
            self.assertEqual(price["json_bytes"], blank.framing + max(2, 1 + n * 3))


class Overlap(unittest.TestCase):
    def test_public_threshold_union(self):
        groups = dict(native=["a", "b"], typed=["c"])
        proofs = dict(a=lower(None), b=lower(None, True), c=lower(12))
        native = dict(checked=2, exceeds_rows=2)
        body = dict(native=dict(observations=native), typed=dict(observations=dict(checked=1, exceeds_rows=0)))
        bounds = dict(row_limit=costs.ROWS, groups=body)
        self.assertEqual(bridge.merge(groups, proofs, {"b"}, bounds),
                         ({"a", "b"}, dict(confirmed=2, repeated=1, new=1)))
        for changes in (dict(native=["a", "a"]), dict(native=["a"]), dict(typed=["b"])):
            with self.assertRaises(ValueError):
                bridge.merge(groups | changes, proofs, {"b"}, bounds)
        native["exceeds_rows"] = 1
        with self.assertRaises(ValueError):
            bridge.merge(groups, proofs, {"b"}, bounds)

    def test_conflicts_and_known_empty(self):
        cases = list("abcdef")
        batches = {"a": dict(a=1, b=3, c=0, d=costs.ROWS + 1), "b": dict(a=2, c=0)}
        proofs, meta = reference.reconcile(cases, batches, set("bde"))
        self.assertEqual([x.kind() for x in proofs.values()],
                         ["conflict", "conflict", "exact", "exact", "threshold", "unknown"])
        self.assertEqual([x.floor() for x in proofs.values()], [None, None, 0, costs.ROWS + 1, costs.ROWS + 1, None])
        self.assertEqual(meta["overlap"], {"b": 1, "also_above_threshold": 1})
        self.assertEqual(meta["conflicts"], {"threshold": 1, "exact": 1})
        for labels, sets, lower_bounds in [(["a", "a"], {}, set()), (cases, {}, {"g"}),
                                           (cases, {"bad": {"g": 0}}, set()), (cases, {"bad": {"a": True}}, set())]:
            with self.assertRaises(ValueError):
                reference.reconcile(labels, sets, lower_bounds)

    def test_stage_and_size_partitions(self):
        rows = [Attempt("a", [0, "other"], 0, 4, 2), Attempt("b", "oversized_rows", 100_002, 6, None),
                Attempt("c", "oversized_rows", 100_001, 9, None), Attempt("d", "memory_limit", None, 7, None),
                Attempt("e", "oversized_rows", 100_001, 1, None), Attempt("f", "timeout", None, 5, None),
                Attempt("g", "unsupported_bnode", 1, 2, None)]
        widths = {r.case: costs.Width(40, 33, 32) for r in rows}
        proofs = dict(a=lower(0), b=lower(None), c=lower(None, True), d=lower(None, True),
                      e=lower(5), f=lower(None), g=lower(200_000))
        table = costs.panel(rows, widths, proofs, {"a": ("ref", [0, "expected"])})
        overall = table["all"]
        self.assertEqual(overall["typed"], {"no_match": 1})
        self.assertEqual(overall["worker_sizes"],
                         {"agree": 1, "unverified": 1, "above_threshold": 1, "no_size": 2, "mismatch": 2})
        self.assertEqual(overall["independent_floors"]["delivery"], 3)
        self.assertEqual(overall["extra_native_exclusions"], 1)
        self.assertEqual(overall["contradictions"], {"complete_exceeds_cap": 1, "row_limit_below_cap": 1})
        self.assertEqual(overall["attempt_wall_ns"], dict(no_exclusion=5, unresolved=11, delivery_excluded=18))
        self.assertEqual(table["by_stage"]["execution_limit"]["assigned"], 2)
        with self.assertRaises(ValueError):
            costs.panel(rows[:-1], widths, proofs, {})

    def test_blank_policy_and_overlapping_barriers(self):
        body = b'{"head":{"vars":["x1"]},"results":{"bindings":[{"x1":{"type":"bnode","value":"q"}}]}}'
        self.assertEqual(check_body(body, {"x1"}, 1, 1)["status"], "unsupported_bnode")
        self.assertEqual(check_body(body, {"x1"}, 1, 1, ISOLATED_BNODES)["status"], "ok")
        proofs = dict(a=lower(1), b=lower(costs.ROWS + 1), c=lower(None), d=lower(0))
        widths = {key: costs.Width(40, 33, 32) for key in proofs}
        self.assertEqual(costs.comparison(widths, proofs, {"a", "b", "c"}),
                         dict(blank_inputs=3, checked=2, overlap_delivery=1, additional=1, upper_bound=2))

    def test_monotone_joint_caps(self):
        proofs = dict(a=lower(None), b=lower(None, True), c=lower(1000), d=lower(700_000), e=lower(0))
        widths = {key: costs.Width(40, 128, 40) for key in proofs}
        grid = costs.cap_grid(widths, proofs)
        for x, y in product(grid, repeat=2):
            if all((x[k] or 10**15) <= (y[k] or 10**15) for k in ("max_rows", "max_bytes")):
                self.assertLessEqual(x["upper_bound"], y["upper_bound"])
        for cell in grid:
            self.assertEqual(sum(cell[k] for k in ("rows_only", "bytes_only", "both", "upper_bound")), 5)


class Evidence(unittest.TestCase):
    def test_archived_baseline(self):
        cases = ordered("full")
        bags, batches, lower_bounds, inputs = reference.base(cases)
        proofs, meta = reference.reconcile([c.key for c in cases], batches, lower_bounds)
        public = parse(columns.SYNTAX.with_name("public.json").read_bytes())
        self.assertEqual(meta, public["agreement"])
        self.assertEqual(inputs, public["sources"])
        self.assertEqual(sum((p.floor() or 0) > costs.ROWS for p in proofs.values()), 818)
        self.assertEqual(report.controls(proofs, bags), public["controls"])
        # Reprice row limits only. This replay needs neither the query text nor the RDF store.
        widths = {key: costs.width(columns.Columns((), ())) for key in proofs}
        for name, group in report.historical(widths, proofs, bags).items():
            release = public["logs"][name]
            self.assertEqual(group["run"], release["run"])
            for field in ("typed", "statuses", "worker_sizes", "references", "attempt_wall_ns"):
                self.assertEqual(group["all"][field], release["all"][field])
            self.assertEqual(group["all"]["typed"], {"match": 1211})
            self.assertEqual(group["all"]["independent_floors"]["row_cap"], 818)

    def test_syntax_and_extension(self):
        syntax = parse(columns.SYNTAX.read_bytes())
        self.assertEqual(syntax["arq"], digest((columns.ROOT / "Required.java").read_bytes()))
        self.assertEqual(sum(n for _, _, n in syntax["shapes"]), 2658)
        result = parse(columns.SYNTAX.with_name("optional.json").read_bytes())
        self.assertEqual(result["sources"]["optional_sha256"], digest(reference.SUMMARY.read_bytes()))
        self.assertEqual(result["agreement"]["overlap"], {"optional": 29, "also_above_threshold": 4})
        self.assertEqual(result["corpus"]["upper_bound"], 1826)
        self.assertEqual(result["comparison"],
                         dict(blank_inputs=29, checked=29, overlap_delivery=1, additional=28, upper_bound=1798))
        self.assertEqual(sum(f["delivery_excluded"] for f in result["families"].values()), 832)
        for group in result["logs"].values():
            self.assertEqual(group["all"]["assigned"], 2658)
            self.assertEqual(group["all"]["independent_floors"]["delivery"], 832)
            self.assertEqual(group["all"]["contradictions"], {})
            self.assertEqual(group["by_status"]["memory_limit"]["independent_floors"]["delivery"], 344)
