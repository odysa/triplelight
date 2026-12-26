"""Version 3 admission and compatibility checks. No JVM or graph access."""

from collections import Counter
from copy import deepcopy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bench.vldb.wdbench import gap_attempts, gap_bindings, gap_isolated as isolated, gap_provenance as proof
from audit_pack import encoded, parse
from prepare import digest
import run


class Gate(unittest.TestCase):
    def setUp(self):
        self.plan = isolated.registration()
        self.cases = {k: [*v, 0] for k, v in self.plan["controls"].items()}
        self.cases.update(dict.fromkeys(self.plan["targets"], "timeout"))
        self.key = next(iter(self.plan["targets"]))
        self.rows = self.plan["targets"][self.key]["rows"]
        self.cases[self.key] = [self.rows, "0" * 64, 1]

    def test_complete_controls_only_and_no_partial_answers(self):
        bags, counts, coverage = isolated.projected(self.plan, self.cases, None)
        self.assertEqual(bags, {self.key: self.cases[self.key][:2]})
        self.assertEqual(counts, {self.key: 1})
        self.assertEqual(coverage["all"], {"ok": 1, "timeout": 42})
        for value in (
            None,
            "count_mismatch",
            "missing_blank",
            "unattempted",
            [self.rows, "0" * 64],
            [self.rows + 1, "0" * 64, 1],
            [self.rows, "0" * 64, 0],
            [self.rows, "0" * 64, True],
            [self.rows, "0" * 64, self.rows + 1],
            [self.rows, "bad", 1],
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                isolated.projected(self.plan, self.cases | {self.key: value}, None)
        control = next(iter(self.plan["controls"]))
        for cases in (
            self.cases | {control: "timeout"},
            self.cases | {self.key: "timeout"},
            dict(list(self.cases.items())[:-1]),
            dict(reversed(list(self.cases.items()))),
        ):
            with self.assertRaises(ValueError):
                isolated.projected(self.plan, cases, None)

    def test_open_path_requires_second_comparison(self):
        key = isolated.primary.scope.OPEN
        target = self.plan["targets"][key]
        self.cases[key] = [target["rows"], "f" * 64, target["bag"]["blank_nodes"]]
        with self.assertRaisesRegex(ValueError, "open-path bag"):
            isolated.projected(self.plan, self.cases, None)
        checked = isolated.projected(self.plan, self.cases, target["bag"])
        self.assertIn(key, checked[0])

    def test_reject_unsealed_or_sensitivity_capture(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            with self.assertRaisesRegex(ValueError, "unsealed"):
                isolated.capture(path, path)
            (path / "reference.json").write_bytes(encoded({"format": "blank-reordered"}))
            with self.assertRaisesRegex(ValueError, "unsealed"):
                isolated.capture(path, path)

    def test_wrong_blank_count_cannot_match(self):
        bag = self.cases[self.key][:2]
        row = dict(status="ok", typed=bag, reference="match", blank_nodes=1)
        for count in (0, 2):
            with self.assertRaisesRegex(ValueError, "contradictory blank count"):
                gap_attempts.summary(
                    {self.key: row}, [self.key], {self.key: bag}, {self.key: self.rows}, {self.key: count}
                )


class Published(unittest.TestCase):
    def test_projection_and_tampering(self):
        record = parse(isolated.PROOF.read_bytes())
        self.assertEqual(digest(encoded(record)), isolated.PROOF_SHA)
        bags, blanks = isolated.additions()
        self.assertEqual(bags.keys(), blanks.keys())
        self.assertEqual(len(bags), record["coverage"]["all"]["ok"])
        self.assertEqual((len(bags), sum(b[0] for b in bags.values())), (25, 458124))
        self.assertEqual(
            record["coverage"]["all"], {"ok": 25, "timeout": 9, "client_timeout": 6, "unsupported_bnode": 3}
        )

        self.assertEqual(sum(record["coverage"]["all"].values()), 43)
        for field in (
            "heap_mib",
            "reference_sha256",
            "registration_sha256",
            "samples_sha256",
            "format",
            "coverage",
        ):
            altered = deepcopy(record)
            altered[field] = 1 if field == "heap_mib" else "a" * 64
            with self.assertRaises(ValueError):
                isolated.verify(altered)

    def test_post_hoc_comparison_to_packed_panel(self):
        from bench.vldb.wdbench import gap_audit as historical

        folder, matrix, snapshot = historical.packed_panel()
        key = "multiple_bgps/450"
        expected = isolated.additions()[0][key]
        self.assertEqual(expected, snapshot["cases"][key]["typed"])
        outcomes = Counter()
        for name in historical.packed_matrix.TRIALS:
            raw = (folder / f"wd-{name}" / "public.json").read_bytes()
            self.assertEqual(digest(raw), matrix["files"][name])
            rows, _ = historical.packed_matrix.read_trial(name, parse(raw))
            for arm, samples in rows.items():
                self.assertEqual(samples[key], expected)
                outcomes[arm.split(".")[0]] += 1
        self.assertEqual(outcomes, {"http": 19, "ids": 19})

    def test_v3_only_applies_to_isolated_protocol(self):
        with self.assertRaisesRegex(ValueError, "wrong reference"):
            proof.frozen(None, isolated.EXPORT_SHA)
        baseline, _ = proof.frozen(run.ISOLATED_BNODES, isolated.BASE)
        current, sizes, blanks = proof.reference_data(run.ISOLATED_BNODES, isolated.EXPORT_SHA)
        additions, counts = isolated.additions()
        self.assertEqual(len(baseline), 1224)
        self.assertEqual((len(current), sum(n <= 100000 for n in sizes.values())), (1249, 1247))
        self.assertTrue(baseline.keys().isdisjoint(additions))
        self.assertEqual(current, baseline | additions)
        self.assertEqual(blanks, {"c2rpqs/526": 1} | counts)
        self.assertEqual(sizes, {k: v[0] for k, v in current.items()})

    @unittest.skipUnless(
        os.environ.get("WDBENCH") and os.environ.get("WDBENCH_BLANK_PRIMARY"),
        "requires the pinned query checkout and sealed primary",
    )
    def test_local_export(self):
        source, folder = Path(os.environ["WDBENCH"]), Path(os.environ["WDBENCH_BLANK_PRIMARY"])
        with TemporaryDirectory() as tmp:
            base, output = Path(tmp) / "base.json", Path(tmp) / "combined.json"
            gap_bindings.export(source, base, True)
            n, checksum = isolated.export(source, folder, base, output)
            self.assertEqual(checksum, isolated.EXPORT_SHA)
            body = parse(output.read_bytes())
            self.assertEqual(n, len(body["answers"]))
            self.assertEqual(body["answers"], proof.frozen(run.ISOLATED_BNODES, checksum)[0])
            self.assertEqual(set(body["source_by_case"]), set(body["answers"]))
            with self.assertRaises(ValueError):
                isolated.export(source, folder, output, base)
