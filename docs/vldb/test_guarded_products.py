"""Check shape selection, arm isolation, fallback and accounting on anonymous inputs."""

from collections import Counter
from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import guarded_capture as capture, guarded_fixture as fixture, guarded_scope as scope, guarded_score as score
from factor_diagnostic import encoded
from factor_scope import digest


def body(atoms):
    return ("SELECT * WHERE { " + atoms + " }").encode()


class Shape(unittest.TestCase):
    def test_strict_components_and_mirror_exclusion(self):
        anchor = "?x0 <urn:p> ?x1 . ?x0 <urn:g> <urn:t>"
        one = "?x4 <urn:a> ?x3"
        for text in (anchor, one, one + " . ?x5 <urn:p> ?x6", anchor + " . ?x1 <urn:z> ?x2",
                     anchor + " . ?x0 <urn:z> ?x2 . " + one, anchor + " . ?x2 ?x3 ?x4",
                     anchor + " . ?x2 <urn:z> ?x2", anchor + " . <urn:z> <urn:z> <urn:t>",
                     anchor + " OPTIONAL { " + one + " }"):
            self.assertIsNone(scope.classify(body(text)), text)
        repeated = ["?x0 <urn:g> <urn:t>"] * 15
        for k in (14, 15):
            query = body(" . ".join([one, "?x1 <urn:p> ?x0", *repeated[:k]]))
            shape = scope.classify(query)
            self.assertIsNone(scope.singles.disjoint(query))
            self.assertEqual(shape, scope.Shape(16, 2, 15, 2, 1) if k == 14 else None)

    def test_generated_graph_and_precise_cap_controls(self):
        jobs = list(fixture.queries())
        self.assertEqual((len(jobs), len(set(jobs)), len(fixture.graph().splitlines())), (15, 15, 1031))
        self.assertEqual(sum(j.lower.bit_length() > 64 for j in jobs), 3)
        self.assertEqual(sum(j.lower.bit_length() > 128 for j in jobs), 1)
        self.assertEqual(sum(j.lower == 0 for j in jobs), 4)
        self.assertEqual(sum(j.shape is None for j in jobs), 1)
        self.assertEqual(sum(j.shape.incoming for j in jobs if j.shape), 1)

    def test_order_and_no_inherited_controls(self):
        jobs = list(fixture.queries())
        tasks = list(capture.tasks(jobs))
        self.assertEqual(len(set(tasks)), 2 * len(jobs))
        for i, job in enumerate(jobs):
            labels = tuple(m for j, m in tasks if job == j)
            self.assertEqual(labels, capture.MODES[::-1] if i % 2 else capture.MODES)
        with patch.dict(os.environ, {"TL_FACTOR_PRODUCT": "wide", "TL_OPTIONAL_ROOTS": "packed",
                                     "TRIPLELIGHT_TRACE_PLAN": "0", "TL_PACKED_BORROW": "split"}):
            off, wide = (capture.settings(m, None)[0] for m in capture.MODES)
            self.assertEqual(wide, dict(off, TL_FACTOR_PRODUCT="guarded"))
            self.assertNotIn("TL_FACTOR_PRODUCT", off)
            self.assertNotIn("TL_OPTIONAL_ROOTS", off)
            self.assertNotIn("TL_PACKED_BORROW", off)
            self.assertEqual(off["TL_OPTIONAL_MASS"], "direct")
            self.assertEqual(off["TRIPLELIGHT_TRACE_PLAN"], "1")


class Verification(unittest.TestCase):
    def setUp(self):
        self.job = next(fixture.queries())
        self.header = b"plan_trace strategy=count-product-guarded patterns=3 in=1 out=1 us=1 descriptor_bytes=64"
        self.work = b" components=2 seeks=3 counts=4"
        self.good = self.header + self.work + b" bits=21 materialized_rows=0"
        self.ordinary = (b"plan_trace strategy=optional-mass patterns=0 in=1 out=1 us=2 descriptor_bytes=64 "
                         b"components=2 exceptions=0 seeks=3 counts=4 repeated=0 corrections=0 outcome=accepted")
        self.row = dict(status="ok", number=self.job.lower)
        self.denied = self.header.replace(b"out=1", b"out=0") + b" outcome=budget"

    def test_probe_match_requires_two_correct_activations(self):
        first, second = dict(self.row), dict(self.row)
        first["route"] = score.route(self.ordinary, "direct", self.job, first)
        second["route"] = score.route(self.good, "guarded", self.job, second)
        self.assertEqual(score.comparison(first, second), "checked")
        self.assertEqual(second["work"], dict(descriptor_bytes=64, components=2, seeks=3, counts=4))
        self.assertTrue(score.valid_work(self.job.shape, first["work"], self.row["number"]))
        self.assertTrue(score.valid_work(self.job.shape, dict(components=1, counts=9, seeks=3), 0))
        self.assertFalse(score.valid_work(self.job.shape, dict(components=2, counts=10, seeks=3), 1))
        self.assertFalse(score.valid_work(self.job.shape, dict(components=1, counts=2, seeks=1), 1))
        second["work"]["counts"] += 1
        self.assertEqual(score.comparison(first, second), "different_work")
        self.assertEqual(score.comparison(first, dict(second, number=0)), "mismatch")
        self.assertEqual(score.comparison(first, {"status": "timeout"}), "incomplete")
        self.assertEqual(score.comparison(first, first), "different_strategy")

    def test_malformed_outcome_and_refusal_with_fallback(self):
        row = self.row
        for bad in (self.good.replace(b"bits=21", b"bits=20"), self.good.replace(b"components=2", b"components=1"),
                    self.good.replace(b"patterns=3", b"patterns=1"), self.good + b"\n" + self.good,
                    self.good + b"\n" + self.ordinary):
            self.assertTrue(score.route(bad, "guarded", self.job, row).startswith("invalid"))
        overflow = self.header.replace(b"out=1", b"out=0") + self.work + b" outcome=overflow"
        self.assertEqual(score.route(overflow, "guarded", self.job, row), "invalid_error")
        failed = dict(status="storage_error")
        self.assertEqual(score.route(overflow, "guarded", self.job, failed), "overflow")
        self.assertEqual(score.route(b"", "guarded", self.job, failed), "unconfirmed")
        refused = self.denied + b"\n" + self.ordinary
        self.assertEqual(score.route(refused, "guarded", self.job, row), "declined_direct")
        self.assertEqual(score.route(refused, "direct", self.job, row), "invalid_route")

    def test_lower_bound_never_becomes_exact(self):
        bound = replace(self.job, exact=False)
        self.assertEqual(score.witness(bound, self.row), "compatible")
        self.assertEqual(score.witness(bound, dict(self.row, number=0)), "contradiction")
        self.assertEqual(score.witness(self.job, self.row), "match")
        self.assertEqual(score.witness(self.job, dict(self.row, number=0)), "mismatch")

    def test_prior_pressure_blocks_every_request_without_opening_store(self):
        items = list(fixture.queries())
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "private"
            previous = dict(blocked="window")
            with patch.object(capture, "release", return_value={}), patch.object(capture, "collect") as run:
                capture.capture(items, {}, target, None, None, None, previous)
                self.assertFalse(run.called)
            self.assertEqual((target / "previous.json").read_bytes(), encoded(previous))
            self.assertIsNone(score.read(target / "complete.json")["source"])
            table = Counter()
            for i, (p, mode) in enumerate(capture.tasks(items)):
                packet = score.read(target / f"{i:03}.json")
                self.assertEqual(packet["query"], digest(p.query))
                row = score.score(target / f"{i:03}", packet, p, mode)
                table[mode, row["status"]] += 1
            self.assertEqual(table, {(mode, "window"): len(items) for mode in capture.MODES})


class Sequence(unittest.TestCase):
    def test_predecessors_check_order_and_attempted_suffix(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            primary = dict(attempted=454, blocked=None)
            queries = [digest(str(i).encode()) for i in range(3)]
            bags = dict(assignments=3, queries=digest(encoded(queries)))
            controls = capture.prior.WITH_DEFER
            plan = dict(controls=list(controls), attempts=48, primary=capture.prior.PRIMARY,
                        blank=digest(encoded(bags)))
            pin = digest(encoded(plan))
            (root / "sequence.json").write_bytes(encoded(dict(primary=primary, plan=pin)))
            for name, frozen in (("blank", bags), ("timeout", plan)):
                folder = root / name
                folder.mkdir()
                stamp = dict(worker=dict(revision=capture.prior.REVISION, sha256="a"*64), source=None)
                (folder / "schedule.json").write_bytes(encoded(frozen))
                (folder / "complete.json").write_bytes(encoded(stamp))
                for group, query in enumerate(queries):
                    packet = dict(query=query, reply=dict(status="window"))
                    if name == "blank":
                        (folder / f"{group}.json").write_bytes(encoded(packet))
                    else:
                        for i, mode in enumerate(controls[group:] + controls[:group]):
                            (folder / f"{16*group+i:03}.json").write_bytes(encoded(dict(packet, mode=mode)))
            with patch.object(capture, "EARLIER", pin), patch.object(capture.prior, "primary_closed", return_value=primary):
                result = capture.previous(None, root)
                self.assertEqual(result["blocked"], "window")
                self.assertEqual(result["attempted"], dict(blank=0, timeout=0))
                self.assertEqual(result["skips"], dict(window=51))
                (root / "timeout/001.json").write_bytes((root / "timeout/000.json").read_bytes())
                with self.assertRaises(ValueError):
                    capture.previous(None, root)

    def test_registered_assignment_digest_and_previous_denominators(self):
        results = Path(__file__).resolve().parents[2] / "bench/results"
        root = results / "wd-guarded-products"
        plan = score.read(root / "schedule.json")
        sources = score.read(root / "scope.json")
        self.assertEqual(digest(encoded(sources)), plan["scope"])
        self.assertEqual(plan["scope"], "2e29c9968caccdaafba9a8dac97303b62740544d998dfc9d65836e740ea0ad3e")
        self.assertEqual(plan["worker"], capture.REVISION)
        prefix = {k: value for k, value in plan.items() if k != "worker"}
        self.assertEqual(digest(encoded(prefix)), "7459cdbf650d1c9298039dd97b3195ca85a8d1922cadeec231f24715b3f26662")
        self.assertEqual(plan["attempts"], sources["assigned"] * len(capture.MODES))
        self.assertEqual(sources["tiers"], dict(joint_refusal=86, control=20))
        self.assertEqual(sum(row["assigned"] for row in sources["shapes"]), sources["assigned"])
        for key, path in (("primary", "wd-terminal-products"), ("earlier", "optional-rematch")):
            self.assertEqual(plan[key], digest((results / path / "schedule.json").read_bytes()))
