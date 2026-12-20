"""Rebuild Wave 72 coverage, row distributions and all published ledger checks offline."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit_pack import parse
import counts
import report


RESULTS = Path(__file__).resolve().parents[2] / "results"
OLD = RESULTS / "vldb-wave68"
NEW = RESULTS / "vldb-wave72"


class CountReceipts(unittest.TestCase):
    def test_manifest_and_ledgers(self):
        expected = {}
        for line in (NEW / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split("  ")
            self.assertNotIn(name, expected)
            expected[name] = digest
        actual = {str(p.relative_to(NEW)): sha256(p.read_bytes()).hexdigest()
                  for p in NEW.rglob("*") if p.is_file() and p.name != "SHA256SUMS"}
        self.assertEqual(actual, expected)
        sidecars = sorted((NEW / "counts").glob("*/*-counts.json"))
        self.assertEqual(len(sidecars), 11)
        for path in sidecars:
            name = path.name.removesuffix("-counts.json")
            source = NEW if name in ("sweep4", "sweep7") else OLD
            pack = source / path.parent.name / (name + ".json")
            self.assertEqual(counts.main(["check", str(pack), str(path)]), 0)

    def test_rows_beyond_cap(self):
        table = parse((NEW / "counts/full/wdoptional-ids-counts.json").read_bytes())["modes"]["ids"]
        totals = table["totals"]
        self.assertEqual((totals["known_counts"], totals["known_rows"]), (1763, 2806742247))
        sizes = [n for n in table["series"]["row_counts"] if n is not None and n > 100000]
        self.assertEqual((len(sizes), sum(sizes)), (577, 2798530331))
        for limit, cases, rows in [(250000, 73, 12180872), (500000, 86, 29894480),
                                   (1000000, 100, 69936602), (10000000, 251, 1177527271),
                                   (100000000, 67, 1508991106)]:
            group = [n for n in sizes if n <= limit]
            self.assertEqual((len(group), sum(group)), (cases, rows))
            sizes = [n for n in sizes if n > limit]
        self.assertFalse(sizes)

    def test_gate_change(self):
        for name in ("sweep4", "sweep7"):
            previous = parse((OLD / "gate/wdoptional.json").read_bytes())
            current = parse((NEW / f"gate/{name}.json").read_bytes())
            sizes = parse((NEW / f"counts/gate/{name}-counts.json").read_bytes())
            self.assertEqual(previous["budgets"], current["budgets"])
            for mode, cap in [("http", "oversized_bytes"), ("ids", "oversized_rows")]:
                before = previous["modes"][mode]["outcomes"]
                after = current["modes"][mode]["outcomes"]
                self.assertEqual({k: (before[k], v) for k, v in after.items() if before[k] != v},
                                 {"c2rpqs/86": ("memory_limit", cap)})
                counts_by_case = dict(zip(after, sizes["modes"][mode]["series"]["row_counts"], strict=True))
                self.assertEqual(counts_by_case["c2rpqs/86"], 9182237 if mode == "ids" else None)

    def test_tables(self):
        with TemporaryDirectory() as folder:
            for suite in ("full", "gate"):
                out = Path(folder) / (suite + ".md")
                args = [out, "--scope", OLD / "scope.json"]
                if suite == "gate":
                    expected = NEW / "gate/report.md"
                    args += ["--original", OLD / "gate/original.json", "--derived", OLD / "gate/derived.json",
                             "--candidate", "wdoptional", OLD / "gate/wdoptional.json",
                             "--candidate", "sweep4", NEW / "gate/sweep4.json",
                             "--candidate", "sweep7", NEW / "gate/sweep7.json", "--baseline", "wdoptional"]
                else:
                    expected = NEW / "full.md"
                    args += ["--candidate", "wdoptional", OLD / "full/wdoptional-ids.json"]
                self.assertEqual(report.main(list(map(str, args))), 0)
                self.assertEqual(out.read_bytes(), expected.read_bytes())


if __name__ == "__main__":
    unittest.main()
