"""Detect skipped pairs, worker mode contamination and mislabeled independent answers."""

from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ..anchors import scope
from . import blanks, capture, design, review, validate
from audit_pack import STORE
from factor_diagnostic import encoded, write
from prepare import digest
from run import TRIPLES

QUERY = scope.Case(b"local", ("x", "y"), "eligible", 2, None)


def pair(a, b):
    return {key: dict(type="bnode", value=value) for key, value in [("x", a), ("y", b)]}


def body(rows):
    return encoded(dict(head=dict(vars=["x", "y"]), results=dict(bindings=rows)))


class Sealed(unittest.TestCase):
    def test_linked_answer(self):
        target = blanks.normalize(QUERY.names, [pair("A", "A"), pair("A", "B")])
        reordered = body([pair("a", "b"), pair("a", "a")])
        self.assertEqual(validate.compare(QUERY, 2, reordered), "length")
        self.assertEqual(validate.compare(QUERY, 2, reordered, target), "hdt_renamed")
        wrong = body([pair("a", "b"), pair("c", "c")])
        self.assertEqual(validate.compare(QUERY, 2, wrong, target), "wrong_bag")
        self.assertEqual(validate.compare(QUERY, 2, b"{}", target), "malformed")
        self.assertEqual(validate.compare(QUERY, 1, body([pair("a", "b")]), target), "wrong_length")
        with self.assertRaises(ValueError):
            validate.compare(replace(QUERY, scalar=True), 1, b"{}", target)

    def test_settings(self):
        contaminated = dict(TL_FACTOR_ANCHORS="product", TL_REPR_LOG="debug", TRIPLELIGHT_OTHER="1")
        with patch.dict(os.environ, contaminated):
            for mode in design.MODES:
                env, limits = capture.settings(mode, None)
                self.assertEqual(env["TRIPLELIGHT_TRACE_PLAN"], "1")
                self.assertEqual(env.get("TL_FACTOR_ANCHORS"), "mixed" if mode == "mixed" else None)
                self.assertFalse({"TL_REPR_LOG", "TRIPLELIGHT_OTHER"} & env.keys())
                self.assertEqual(limits["max_rows"], 100000)
        with self.assertRaises(ValueError):
            capture.settings("product", None)

    def test_capture(self):
        plan = design.PLAN.read_bytes()
        self.assertEqual(digest(plan), capture.PIN)
        with TemporaryDirectory() as root:
            folder = Path(root)
            schedule = dict(worker="1" * 40, attempts=2)
            write(folder / "schedule.json", schedule)
            details = []
            tasks = [(m, QUERY) for m in design.MODES]
            for i, (mode, task) in enumerate(tasks):
                unit = folder / f"{i:03}"
                unit.mkdir()
                item = dict(query=digest(task.query), mode=mode, reply=dict(status="window"))
                if i == 0:
                    (unit / "trace").write_bytes(b"")
                    item.update(
                        reply=dict(status="client_timeout", aborted=True), shutdown="aborted", samples=[]
                    )
                details.append(capture.archive(unit, item))
            seal = dict(
                worker=dict(revision=schedule["worker"], sha256="b" * 64),
                source=dict(manifest=STORE, triples=TRIPLES),
                schedule=digest(encoded(schedule)),
                responses=digest(encoded(details)),
                states=dict(client_timeout=1, window=1),
            )
            write(folder / "complete.json", seal)
            result = review.replay(folder, tasks, schedule, {})
            self.assertEqual(result["comparisons"]["select_within"]["grades"], {"unclean to skipped": 1})
            with self.assertRaises(ValueError):
                review.replay(folder, tasks[::-1], schedule, {})
            (folder / "000/trace").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                review.replay(folder, tasks, schedule, {})
