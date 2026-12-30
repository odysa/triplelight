"""Check the release offline, including negative outcomes and unchanged physical output."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acquire
import study as s


class Check(unittest.TestCase):
    def setUp(self):
        self.rows = s.load(s.HERE / "data/runs.csv")

    def test_replay(self):
        tables = s.summarize(self.rows)
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "new"
            s.write(out, tables)
            self.assertEqual(
                {p.name: p.read_bytes() for p in out.iterdir()},
                {p.name: p.read_bytes() for p in (s.HERE / "expected").glob("*.csv")},
            )

    def test_volume(self):
        builds, scans = s.validate(self.rows)
        self.assertEqual((len(builds), len(scans)), (14, 24))
        self.assertEqual(sum(t["bytes"] for t in scans.values()), 57_600_000_000)
        self.assertEqual(sum(t["role"] == "reference" for t in self.rows), 6)
        self.assertTrue(
            all(t["temporary_peak_sampled_bytes"] == 0 and t["attempts"] == 1 for t in self.rows)
        )
        self.assertTrue(all(t["in_blocks"] == 0 for t in self.rows if t["cache"] == "warm"))

    def test_regressions(self):
        build, scans = s.validate(self.rows)
        self.assertLess(build["cold", "dual-ranked"]["wall_ns"], build["cold", "dual-rank11"]["wall_ns"])
        self.assertGreater(
            build["warm", "dual-ranked"]["wall_ns"], build["warm", "dual-rank11"]["wall_ns"]
        )
        self.assertGreater(scans["SPO", "winner"]["scan_ns"], scans["SPO", "radix"]["scan_ns"])
        totals = s.compare(scans, s.ORDERS, "winner", "radix")
        self.assertEqual(
            (totals["wall_wins"], totals["wall_ratio"], totals["wall_median_ratio"]),
            (3, "0.989593", "0.992548"),
        )
        self.assertEqual(sum(scans[o, "winner"]["bypass"] for o in s.ORDERS), 106_235_552)

    def test_invalid_evidence(self):
        for name, k, v in (
            ("build00", "resident", 1),
            ("build03", "same", 0),
            ("build06", "total_ns", 1),
            ("build10", "candidate_sha256", "0" * 64),
            ("build13", "cache", "cold"),
            ("OPS-radix", "scan_ns", 0),
            ("POS-direct", "pushes", 1),
            ("OSP-winner", "aligned", 0),
            ("SOP-winner", "moves", 0),
            ("SPO-winner", "bypass", 1),
            ("SPO-legacy", "witness", "OPS-ref"),
            ("SPO-ref", "status", "timeout"),
            ("OPS-ref", "extra_pages", 0),
            ("PSO-ref", "stderr_bytes", 1),
            ("PSO-ref", "bytes", 0),
            ("SPO-radix", "rows", 0),
            ("OPS-winner", "max_rss_bytes", 0),
        ):
            with self.subTest(name=name, field=k):
                row = next(t for t in self.rows if t["trial"] == name)
                with patch.dict(row, {k: v}), self.assertRaises(ValueError):
                    s.validate(self.rows)
        with self.assertRaises(ValueError):
            s.validate(self.rows[:-1])

    def test_adapters(self):
        pins = s.anchors()
        for name in ("rank13.py", "sweep13.py"):
            self.assertEqual(
                s.digest((s.HERE / "historical" / (name + ".in")).read_bytes()), pins["receipts"][name]
            )
        cmds = list(acquire.commands(Path("restored"), Path("run"), Path("projection")))
        self.assertEqual(len(cmds), 9)
        self.assertEqual(
            cmds[-1],
            [
                "run/rbuild01/rect",
                "build",
                "dual-stars",
                "projection",
                "run/layout01/1-2/index.bin",
                "auto",
            ],
        )


def check_kit(folder):
    sys.path.insert(0, str(folder.resolve(strict=True)))
    import kit

    pins = s.anchors()
    with TemporaryDirectory() as tmp:
        dest = Path(tmp)
        drivers = acquire.prepare_drivers(kit, dest, pins)
        for name in ("steps.py", "all_orders.py"):
            s.require(drivers[name] == pins["old"][name], "inherited driver")
        previous = json.loads((dest / acquire.PRIOR).read_bytes())
        s.require(
            {r["order"]: r["output"]["sha256"] for r in previous["rows"]} == pins["orders"],
            "prior checks",
        )


def check_prior(folder):
    pins = s.anchors()
    with (folder / "data/pins.csv").open(encoding="ascii", newline="") as f:
        prior = {r["name"]: r["sha256"] for r in csv.DictReader(f)}
    s.require(all(prior[k] == v for k, v in pins["old"].items()), "prior receipts")
    proofs = folder / "expected/proofs.csv"
    s.require(s.digest(proofs.read_bytes()) == pins["prior_sweep_bindings"], "prior proof rows")
    with proofs.open(encoding="ascii", newline="") as f:
        s.require({r["order"]: r["sha256"] for r in csv.DictReader(f)} == pins["orders"], "prior orders")
    with (folder / "data/indexes.csv").open(encoding="ascii", newline="") as f:
        (image,) = [r for r in csv.DictReader(f) if r["arm"] == "dual-stars:auto"]
    s.require(
        image["image_sha256"] == pins["image"]["sha256"]
        and int(image["bytes"]) == pins["image"]["bytes"],
        "prior target",
    )


if __name__ == "__main__":
    for option, action in (("--kit", check_kit), ("--prior", check_prior)):
        if option in sys.argv:
            i = sys.argv.index(option)
            action(Path(sys.argv[i + 1]))
            del sys.argv[i : i + 2]
    unittest.main()
