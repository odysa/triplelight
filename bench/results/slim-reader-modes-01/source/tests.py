"""Offline mutation tests for assignment, selector and lineage bindings."""

import argparse
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import launch
import provenance
import verify


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lineage, cls.recipe = verify.local()
        cls.study, cls.tables = launch.tables(args.acquisition, cls.recipe)
        cls.inputs = provenance.previous(args.prior, args.base)
        launch.validated_source(cls.study, cls.inputs[2], cls.recipe)
        provenance.source_checks(cls.inputs, cls.lineage, args)

    def test_scope(self):
        rows = launch.projection(self.study, self.tables)
        self.assertEqual(len(rows), 128)
        self.assertEqual(sum(len(j["workers"]) for j in rows), 512)
        self.assertEqual(sum(j["job"]["slots"] for j in rows), 161792)
        self.assertEqual(provenance.digest(launch.canonical(rows)), self.recipe["assignment_sha256"])
        self.assertEqual(launch.reader("scalar"), ("fast", "offsets", None))
        self.assertEqual(launch.reader("sham"), ("fast", "offsets", "scalar"))
        self.assertEqual(launch.reader("stock"), ("stock", "stock", None))
        with self.assertRaises(ValueError):
            launch.reader("reuse")

    def test_mutated_schedule(self):
        for kind, index, field, bad in (
            ("services", 0, "arm", "stock"), ("services", 1, "position", "1"),
            ("services", 0, "lead", "http"), ("workers", 1, "condition", "cold"),
            ("workers", 511, "stats_files", "1"), ("workers", 0, "completed", "71"),
            ("phases", 0, "condition", "reopen"),
        ):
            with self.subTest(kind=kind, field=field), patch.dict(self.tables[kind][index], {field: bad}):
                with self.assertRaises(ValueError):
                    launch.projection(self.study, self.tables)
        with patch.dict(self.tables["workers"][0], {"launch_sha256": "0" * 64}):
            rows = launch.projection(self.study, self.tables)
            self.assertNotEqual(provenance.digest(launch.canonical(rows)), self.recipe["assignment_sha256"])

    def test_binary_and_programs(self):
        for role in ("stock", "patch", "fast"):
            for api in launch.APIS:
                with patch.dict(self.study["source"]["binaries"][role], {api: "a" * 64}):
                    with self.assertRaises(ValueError):
                        launch.validated_source(self.study, self.inputs[2], self.recipe)
        with patch.dict(self.study["programs"]["protocol"], {"release.json": "b" * 64}):
            with self.assertRaises(ValueError):
                launch.validated_source(self.study, self.inputs[2], self.recipe)
        with patch.dict(self.recipe["selectors"]["H"], {"TL_SLIM_READ": None}):
            with self.assertRaises(ValueError):
                launch.validated_source(self.study, self.inputs[2], self.recipe)

    def test_different_revisions(self):
        files = self.lineage["changed"]
        self.assertEqual(len(files), 13)
        self.assertEqual(sum(bool(r["edits"]) for r in files.values()), 8)
        with patch.dict(self.lineage["guarded"], {"diff": provenance.MEASURED}):
            with self.assertRaises(ValueError):
                provenance.source_checks(self.inputs, self.lineage, args)
        changed = copy.deepcopy(files)
        name = provenance.DISK + "version/slim.rs"
        changed[name]["edits"][-1][1] += 1
        with self.assertRaises(ValueError):
            provenance.check_changes(changed, "measured")
        with patch.dict(files[name], {"measured": files[name]["guarded"]}):
            with self.assertRaises(ValueError):
                provenance.measured_inventories(self.inputs, self.lineage)

    def test_segment_equality(self):
        left, right = b"origin\nx\nend\n", b"origin\ny\nz\nend\n"
        row = dict(lines=[3, 4], edits=[[1, 1, 1, 2]], common=provenance.digest(b"origin\nend\n"),
                   measured=provenance.digest(left), guarded=provenance.digest(right))
        for side, text in (("measured", left), ("guarded", right)):
            provenance.check_changes({"file": row}, side, actual={b"file": text})
            with patch.dict(row, {"common": "0" * 64}), self.assertRaises(ValueError):
                provenance.check_changes({"file": row}, side, actual={b"file": text})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--acquisition", type=Path, default=provenance.ACQUISITION)
    parser.add_argument("--prior", type=Path, default=provenance.PRIOR)
    parser.add_argument("--base", type=Path, default=provenance.BASE)
    parser.set_defaults(experiment=None, guard_tree=None, guard_diff=None, repository=None)
    args, extra = parser.parse_known_args()
    unittest.main(argv=[sys.argv[0], *extra])
