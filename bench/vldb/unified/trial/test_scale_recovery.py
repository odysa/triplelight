"""Negative receipts, cache refusals and complete six-axis integration checks."""

from dataclasses import replace
import json
import os
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import fanout
import matrix
from questions import SPO, encoded
from rescue_audit import prefix, summary, totals
from rescue_plan import design, recipes
from rescue_run import panel
from resources import identity
from scale_policy import read
from test_scale import simulated


class Receipts(unittest.TestCase):
    def test_registration(self):
        x = design()
        self.assertEqual(x["launches"][0], x["launches"][1][::-1])
        self.assertEqual(len(x["recipes"]), 12)
        d = x["recipes"]
        self.assertTrue(d["D-archive"]["historical"])
        self.assertEqual(d["D-archive"]["settings"], d["D-fixed"]["settings"])
        for name in ("D-bulk", "D-paid", "D-queue", "D-both"):
            self.assertEqual(d[name]["reuse"], "D-fixed")
        self.assertEqual(
            d["D-both"]["settings"], d["D-paid"]["settings"] | d["D-queue"]["settings"]
        )
        self.assertEqual(
            d["D-bulk"]["settings"].keys(),
            d["D-paid"]["settings"].keys() & d["D-queue"]["settings"].keys(),
        )
        self.assertEqual(
            x["launches"][0][-3:], ["F-axial", "F-axial-single", "F-axial-posting"]
        )

    def test_denominators(self):
        runs = {
            "a": {"mixed": {"status": "not_started", "phases": []}},
            "b": {
                "mixed": {
                    "status": "timeout",
                    "phases": [{"status": k} for k in ("ok", "ok", "timeout")],
                }
            },
        }
        self.assertEqual(
            totals(runs, "mixed", 697)["timed_queries"],
            dict(not_started=1394, ok=697, timeout=697),
        )

    def test_incomplete(self):
        size = dict(total=123, replicas=0, payload=110, navigation=4, framing=9)
        header = dict(
            engine="axial",
            native=False,
            proof=True,
            format="unified-query-v1",
            open_ns=34,
            size=size,
            queries=2,
        )
        gold = [
            dict(rows=1, slot=i, fold=0, sha256="a" * 64, scalar=None) for i in range(2)
        ]
        with TemporaryDirectory() as d:
            path = Path(d) / "stdout"

            def audit(row):
                path.write_bytes(encoded(header) + encoded(row) + b'{"')
                return prefix(path, "axial", True, size, gold)

            got = audit(gold[0])
            self.assertEqual(
                (got["flushed"], got["tail_bytes"], got["mismatches"]), (1, 2, [])
            )
            for bad in (dict(rows=True), dict(slot=1), dict(sha256=None), dict(fold=2)):
                self.assertEqual(audit(gold[0] | bad)["mismatches"], [0])
            header["proof"] = False
            with self.assertRaises(ValueError):
                audit(gold[0])


@unittest.skipUnless(os.environ.get("RELATION_TRIAL"), "needs the trial executable")
class Exercise(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = Path(os.environ["RELATION_TRIAL"]).resolve()
        rows = sorted(
            (i * 19 + 5, j % 7, 19 + j) for j in range(39) for i in range(j * 2 + 1)
        )
        self.rows = self.root / "rows.bin"
        self.rows.write_bytes(b"".join(SPO.pack(*t) for t in rows))
        self.src = SimpleNamespace(dump=identity(self.rows), rows=lambda: self.rows)
        fanout.prepare(self.rows, self.root / "queries", set(), (3, 50))
        self.dataset = matrix.packet(self.root / "queries", self.src.dump)

    def launch(self, arm, settings, cache=simulated):
        folder = self.root / arm
        target = folder / "image"
        folder.mkdir()
        build = run(
            [self.binary, settings.command, "build", self.rows, target],
            env={**os.environ, **settings.settings},
            capture_output=True,
            check=True,
        )
        prior = dict(image=identity(target), sections=json.loads(build.stdout)["size"])
        child = folder / "fanout"
        with patch("rescue_run.cache", side_effect=cache):
            panel(
                child,
                design(),
                "fanout",
                arm,
                settings,
                self.binary,
                self.src,
                target,
                self.dataset,
                prior,
            )
        return child, prior

    def check(self, folder, prior, settings):
        record = read(folder / "receipt.json")
        return summary(
            folder,
            record,
            "fanout",
            design(),
            settings,
            self.dataset[1],
            prior,
            self.src,
        )[0]

    def test_all_readers(self):
        signatures = {}
        for arm, settings in recipes().items():
            with self.subTest(arm=arm):
                folder, prior = self.launch(arm, settings)
                result = self.check(folder, prior, settings)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(
                    [p["answers"]["flushed"] for p in result["phases"]], [324] * 3
                )
                signatures[arm] = prior["image"]
                if arm.startswith("E-"):
                    rows = (folder / "0" / "stdout").read_bytes().splitlines()
                    self.assertIn("refused", json.loads(rows[1])["extra"])
                    self.assertNotIn(
                        "extra",
                        json.loads(
                            (folder / "1" / "stdout").read_bytes().splitlines()[1]
                        ),
                    )
        self.assertEqual(signatures["E-current"], signatures["E-combined"])
        self.assertTrue(
            all(
                sig == signatures["D-fixed"]
                for arm, sig in signatures.items()
                if arm.startswith("D-")
            )
        )

    def test_counterfeit(self):
        spec = recipes()["F-axial"]
        folder, prior = self.launch("F-axial", spec)
        with self.assertRaises(ValueError):
            self.check(folder, prior, replace(spec, historical=True))
        with self.assertRaises(ValueError):
            self.check(folder, dict(prior, image={"bytes": 1}), spec)
        with (folder / "2" / "stdout").open("ab") as stream:
            stream.write(b" ")
        with self.assertRaises(ValueError):
            self.check(folder, prior, spec)

    def test_page_refusal_does_not_hide_warm(self):
        def refusal(files, state):
            observation = simulated(files, state)
            if state == "cold":
                observation["verified"] = False
                observation["pages"][0]["resident"] = 1
            return observation

        spec = recipes()["D-both"]
        folder, prior = self.launch("D-both", spec, refusal)
        result = self.check(folder, prior, spec)
        self.assertEqual(
            [p["status"] for p in result["phases"]],
            ["ok", "cache_misspecification", "ok"],
        )

    def test_build_refusal_and_fresh_full_replay(self):
        # Run every process, including construction, in the real order. The
        # registration tests cover the fixed 100M dimensions separately.
        from rescue_audit import replay
        from rescue_run import attempt

        n = len(self.dataset[1])
        plan = design()
        plan.update(
            launches=[["A", "F-axial"]],
            requests=dict(mixed=n, scans=n, fanout=n),
            min_free=0,
        )
        arms = {k: recipes()[k] for k in plan["launches"][0]}
        (self.root / "runs").mkdir()
        archive = SimpleNamespace(
            rows=self.src.rows,
            dump=self.src.dump,
            boot="fixture",
            packet=lambda root, part, start: self.dataset,
            distinct=list(range(n)),
        )

        def refusal(files, state):
            obs = simulated(files, state)
            if files[0].name == "rows.bin":
                obs["verified"] = False
                obs["pages"][0]["resident"] = 1
            return obs

        with (
            patch("rescue_run.boot", return_value="fixture"),
            patch("scale_audit.SAMPLE", self.src.dump["bytes"] // SPO.size),
            patch("rescue_audit.HOT", (1, 3, 5, 7)),
            patch("rescue_audit.sensitivity", return_value={}),
        ):
            for name, arm in arms.items():
                with patch(
                    "rescue_run.cache",
                    side_effect=refusal if name == "A" else simulated,
                ):
                    attempt(archive, self.root, plan, 0, name, arm, self.binary)
            result = replay(self.root, archive, plan, arms)
            for part in plan["requests"]:
                self.assertEqual(
                    result["totals"][part]["timed_queries"],
                    dict(not_started=n * 2, ok=n * 2),
                )
            self.assertEqual(
                result["attempts"]["00-A"]["mixed"]["status"], "cache_misspecification"
            )
            self.assertFalse((self.root / "runs/00-F-axial/image").exists())
