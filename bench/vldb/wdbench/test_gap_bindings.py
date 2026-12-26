"""Check independent projected bags, their admission gate and versioned runner exports."""

from copy import deepcopy
import csv
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bench.vldb.wdbench import gap_bindings as bindings, gap_provenance as proof
from docs.vldb import rescore, wd_funnel
from audit_pack import parse


class Bindings(unittest.TestCase):
    def test_ordinary_additions_leave_historical_attempts_intact(self):
        history = parse((rescore.RESULTS / "wd-output-limits/coverage.json").read_bytes())
        needs = history["full_schedule_gaps"]["small_never_matched"]["needs_typed_path"]
        additions = bindings.additions()
        self.assertEqual({k: v[0] for k, v in additions.items()}, needs)
        self.assertEqual(sum(v[0] for v in additions.values()), 1431)
        tags = parse((wd_funnel.ROOT / "summary.json").read_bytes())["runs"]
        with (wd_funnel.ROOT / "intents.tsv").open() as f:
            rows = [r[k] for r in csv.DictReader(f, delimiter="\t") if r["case"] in needs for k in tags]
        self.assertEqual(rows, ["unsupported/memory_limit"] * 30)

    def test_wrong_or_incomplete_capture(self):
        plan = bindings.registered()
        report = parse((bindings.runner.OUTPUT / "bindings-answers.json").read_bytes())
        panel = parse((bindings.runner.OUTPUT / "bindings-controls.json").read_bytes())
        for bad in (
            dict(status="renamed"),
            dict(status="timeout"),
            dict(sha256="a" * 64),
            dict(blanks=1),
            dict(rows=True),
            dict(rows=22),
            dict(distinct=25),
        ):
            with self.subTest(change=bad), self.assertRaises(ValueError):
                modified = deepcopy(report)
                modified["targets"][0].update(bad)
                bindings.verify(plan, modified, panel)
        changed = deepcopy(panel)
        changed["controls"][0]["sha256"] = "a" * 64
        for bad in (changed, dict(panel, keys=panel["keys"][::-1]), dict(panel, controls=panel["controls"][:-1])):
            with self.assertRaises(ValueError):
                bindings.verify(plan, report, bad)

    def test_separate_reference_generations(self):
        for protocol, checksum in bindings.EXPORTS.items():
            original, _ = proof.frozen(protocol, proof.EXPORTS[protocol])
            augmented, counts = proof.frozen(protocol, checksum)
            self.assertEqual(len(augmented), 1223 + int(bool(protocol)))
            self.assertEqual(sum(b[0] <= 100_000 for b in augmented.values()), 1222)
            self.assertEqual(augmented, original | bindings.additions())
            self.assertEqual(counts["paths/128"], 276)
            with self.assertRaises(ValueError):
                proof.frozen(None if protocol else bindings.run.ISOLATED_BNODES, checksum)

    @unittest.skipUnless(os.environ.get("WDBENCH"), "requires the pinned Queries/ checkout")
    def test_pinned_exports(self):
        with TemporaryDirectory() as tmp:
            for protocol, checksum in bindings.EXPORTS.items():
                path = Path(tmp) / f"{protocol}.json"
                n, sha = bindings.export(Path(os.environ["WDBENCH"]), path, bool(protocol))
                self.assertEqual((n, sha), (1223 + int(bool(protocol)), checksum))
                doc = parse(path.read_bytes())
                self.assertEqual(doc["answers"], proof.frozen(protocol, checksum)[0])
                self.assertEqual(doc["provenance"]["bindings_capture"], bindings.RESULT)
                self.assertEqual(
                    {k for k, v in doc["source_by_case"].items() if v == "mapped_hdt_projected"},
                    set(bindings.additions()),
                )

    @unittest.skipUnless(
        os.environ.get("WDBENCH") and os.environ.get("WDBENCH_BINDINGS"),
        "requires the original private acquisition",
    )
    def test_private_replay(self):
        raw, extra = bindings.capture(Path(os.environ["WDBENCH"]), Path(os.environ["WDBENCH_BINDINGS"]))
        self.assertEqual(raw, (bindings.runner.OUTPUT / "bindings-answers.json").read_bytes())
        self.assertEqual(extra, (bindings.runner.OUTPUT / "bindings-controls.json").read_bytes())
