"""Check the sealed anonymous commitments and fault the supplementary join."""

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import gap_provenance, gap_regrade, gap_supplement as proof
from audit_pack import parse
import run


class Commitments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cache = patch.object(gap_provenance, "reference_data", lru_cache()(gap_provenance.reference_data))
        cache.start()
        cls.addClassCleanup(cache.stop)
        cls.public = parse(proof.PUBLIC.read_bytes())
        cls.groups = proof.load()

    def test_distinct_primary_and_supplementary_populations(self):
        primary, _, _ = gap_provenance.reference_data(run.ISOLATED_BNODES, proof.primary.V3)
        witness, pairs = self.groups["witness"], self.groups["pairs"]
        self.assertEqual((len(primary), len(witness), len(pairs)), (1249, 14, 2))
        self.assertEqual(len(set(primary) | set(witness) | set(pairs)), 1265)
        self.assertEqual(pairs["c2rpqs/507"], self.public["witness"]["cases"]["c2rpqs/507"])
        self.assertEqual(self.public["pairs"]["cases"][proof.REFUSAL], "oversized_rows")
        self.assertNotIn(proof.REFUSAL, primary.keys() | pairs.keys() | witness.keys())
        self.assertEqual(witness["c2rpqs/316"], witness["c2rpqs/317"])
        self.assertEqual(sum(v[0] for v in witness.values()), 328318)
        self.assertEqual(sum(v[0] for v in pairs.values()), 8484)

    def test_tampered_shape_runtime_control_and_target(self):
        for path, replacement in (
            (("verifier_sha256", "hdt_pairs"), "0" * 64),
            (("manifest_sha256",), "f" * 64),
            (("pairs", "java"), "different"),
            (("witness", "sealed", "runtime"), "0" * 64),
            (("witness", "cases", "c2rpqs/507", 2), 1),
            (("witness", "cases", "c2rpqs/317", 1), "0" * 64),
            (("pairs", "cases", "c2rpqs/504", 1), "0" * 64),
            (("witness", "cases", "c2rpqs/166", 2), True),
            (("pairs", "cases", proof.REFUSAL), [1, "1" * 64, 1]),
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                record = deepcopy(self.public)
                field = record
                for key in path[:-1]:
                    field = field[key]
                field[path[-1]] = replacement
                proof.verify(record)
        with TemporaryDirectory() as temp:
            stale = Path(temp) / "registration.json"
            stale.write_bytes(proof.pairs.PLAN.read_bytes() + b" ")
            with patch.object(proof.pairs, "PLAN", stale), self.assertRaisesRegex(ValueError, "registration"):
                proof.verify(self.public)

    def test_disjointness_even_if_primary_answer_matches(self):
        bags, counts, labels = gap_provenance.reference_data(run.ISOLATED_BNODES, proof.primary.V3)
        extra = self.groups["pairs"]["c2rpqs/504"]
        changed = dict(bags)
        changed.pop(next(k for k in changed if k.startswith("paths/")))
        changed["c2rpqs/504"] = extra[:2]
        with patch.object(gap_provenance, "reference_data", return_value=(changed, counts, labels)):
            with self.assertRaisesRegex(ValueError, "overlapping"):
                proof.verify(self.public)

    def test_primary_failures_and_count_ties_stay_unscored(self):
        wanted = self.groups["pairs"]
        first, second = wanted
        rows = {first: dict(case=first, status="unsupported_bnode", reference="incomplete", id_rows=wanted[first][0]),
                second: dict(case=second, status="memory_limit", reference="incomplete")}
        before = deepcopy(rows)
        result = gap_regrade.join(rows, wanted)
        self.assertEqual(rows, before)
        self.assertEqual((result["assigned"], result["complete"], result["agreed"]), (2, 0, 0))
        self.assertEqual(result["cases"][first]["count_only"], "tie")
        rows[first]["id_rows"] += 1
        self.assertEqual(gap_regrade.join(rows, wanted)["count_disputes"], [first])
        for bad in (dict(typed=wanted[first][:2]), dict(case=second), dict(reference="match")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                gap_regrade.join({**rows, first: dict(rows[first], **bad)}, wanted)

    def test_equal_counts_and_equal_hashes_cannot_hide_blank_disputes(self):
        expected = self.groups["witness"]["c2rpqs/521"]
        row = dict(status="ok", reference="unverified", typed=expected[:2], blank_nodes=expected[2])
        self.assertTrue(gap_regrade.assess(row, expected)["agreement"])
        for change, diff in ((dict(blank_nodes=1), ["blank_nodes"]),
                             (dict(typed=[expected[0], "0" * 64]), ["typed_sha256"])):
            self.assertEqual(gap_regrade.assess(dict(row, **change), expected)["differences"], diff)
        for invalid in (dict(reference="match"), dict(blank_nodes=True), dict(typed=[True, "a" * 64])):
            with self.assertRaises(ValueError):
                gap_regrade.assess(dict(row, **invalid), expected)
