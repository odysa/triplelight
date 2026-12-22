"""Validate all native generated counts, including late zeros, declined shapes and range errors."""

from collections import Counter
from pathlib import Path
import unittest

from . import guarded_fixture as stars, product_fixture as atoms
from audit_pack import parse
from factor_diagnostic import encoded
from factor_scope import digest

RESULTS = Path(__file__).resolve().parents[2] / "bench/results"


class NativeProducts(unittest.TestCase):
    def receipt(self, folder, fixture, pin, order):
        raw = (RESULTS / folder / "fixture.json").read_bytes()
        self.assertEqual(digest(raw), pin)
        result = parse(raw)
        self.assertEqual(result["worker"]["revision"], fixture.capture.REVISION)
        self.assertEqual(result["source"]["graph"], digest(fixture.graph()))
        self.assertEqual(result["source"]["triples"], len(fixture.graph().splitlines()))
        attempts = result["attempts"]
        self.assertEqual(digest(encoded(attempts)), result["transcript"])
        self.assertEqual([(a["case"], a["mode"]) for a in attempts], list(order))
        self.assertTrue(all(a["shutdown"] == "complete" for a in attempts))
        self.assertEqual(Counter(a["answer"] for a in attempts), result["answers"])
        return result

    def test_single_patterns(self):
        jobs = list(atoms.items())
        lookup = {p.query: p.key for p in jobs}
        order = ((lookup[q], m) for q, m in atoms.capture.assignment(jobs))
        output = self.receipt("wd-terminal-products", atoms,
                              "614f710077ffecb5025abe3f2582484d95ab82fdd597836a95f994b28498be44", order)
        expected = {p.key: p.count for p in jobs}
        for row in output["attempts"]:
            key = row["case"]
            wide = row["mode"] == "wide"
            bits = expected[key].bit_length()
            self.assertEqual(row["bits"], bits)
            self.assertEqual(row["peak"], 8 if wide else 0)
            if bits > (128 if wide else 64):
                self.assertEqual(row["answer"], "outside_storage_error")
            elif key == "last_resolved" and not wide:
                self.assertEqual(row["answer"], "storage_error")
            else:
                self.assertEqual(row["answer"], "match")
                self.assertEqual(row["route"], "wide" if wide else "ordinary")
            if row["route"] == "wide":
                self.assertGreater(row["probes"], 0)

    def test_guarded_product(self):
        jobs = list(stars.queries())
        expected = {p.key: p for p in jobs}
        order = ((p.key, mode) for p, mode in stars.capture.tasks(jobs))
        output = self.receipt("wd-guarded-products", stars,
                              "50530a41ef7eab907d1ecaded38f39a107f29a209f3df409a0cb7e97be43e7ef", order)
        paired = {}
        for row in output["attempts"]:
            key = row["case"]
            job = expected[key]
            special = row["mode"] == "guarded" and job.shape is not None
            bits = job.lower.bit_length()
            fits = bits <= (128 if special else 64)
            self.assertEqual(row["bits"], bits)
            self.assertIs(row["fits"], fits)
            self.assertEqual(row["peak"], 72 if special else 64)
            self.assertEqual(row["answer"], "match" if fits else "storage_error")
            if not fits:
                self.assertEqual(row["route"], "overflow" if special else "unconfirmed")
            else:
                self.assertEqual(row["route"], "guarded" if special else "direct")
                self.assertEqual(paired.setdefault(key, row["probes"]), row["probes"])
            if row["probes"] is not None:
                self.assertTrue(stars.score.valid_work(job.shape, row["probes"], job.lower))
        self.assertEqual(output["comparisons"], dict(checked=11, different_strategy=1, incomplete=3))
