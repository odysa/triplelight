"""Rebuild every physical scalar witness and bind joint search receipts to their controls."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from check_departure import PHYSICAL, check_point
from check_output import RESULTS, original
from departure_bound import Problem
from departure_replay import parse, run
from output_schedule import ENTRY, Trace
from pos_oracle import greedy
from pos_stream import CONTROLS
from stream_certificate import SCENARIOS

FOLDER = RESULTS / "vldb-pos-departure-v1"
PRIOR = RESULTS / "vldb-pos-forecast-v1"


class Replay(unittest.TestCase):
    def test_all_control_witnesses(self):
        with TemporaryDirectory() as folder:
            exe = Path(folder)/"replay"
            src = Path(__file__).with_name("buffer_replay.rs")
            subprocess.run(["rustc", "--edition", "2024", "-O", "-D", "warnings",
                            src, "-o", exe], check=True)
            verified = discounts = 0
            for graph in CONTROLS:
                prior = PRIOR/(graph+".json")
                journal = RESULTS/"vldb-pos-journal-v1"/graph
                new = run(exe, prior, journal)
                expected = json.loads((FOLDER/(graph+".json")).read_bytes())
                for k in ("version", "graph", "input_bytes", "input_sha256", "raw",
                          "prior_sha256", "rows"):
                    self.assertEqual(new[k], expected[k])
                observed = parse(new["raw"], json.loads(prior.read_bytes()))
                source = json.loads((journal/"receipt.json").read_bytes())
                frames = original(graph, source["snapshot"])[0]
                for name, report in observed.items():
                    selected = set() if name == "inline" else greedy(frames, *SCENARIOS[name])
                    problem = Problem(Trace(tuple(f.physical for f in frames),
                                      tuple(ENTRY+(22 if i in selected else f.local)
                                            for i, f in enumerate(frames))), capped=True)
                    for mode, row in report.items():
                        check_point(problem, mode, row)
                        verified += 1
                    discounts += int(report["terminal"]["value"] < report["quadratic"]["value"])
            self.assertEqual((verified, discounts), (126, 14))

    def test_receipts_and_ablations(self):
        seal = sha256()
        for path in sorted(FOLDER.iterdir()):
            seal.update(path.read_bytes())
        self.assertEqual(seal.hexdigest(),
                         "b109010e3712e6b9084c5ada96afd0b11c1b0232fb7e12584fe93f7dfb1aa92e")
        cases = json.loads((FOLDER/"witnesses.json").read_bytes())
        old = json.loads((RESULTS/"vldb-pos-pool-v1/certificate.json").read_bytes())
        self.assertEqual(cases["cases"].keys(), old["bounds"].keys())
        totals = Counter()
        for key, result in cases["cases"].items():
            row = result["comparison"]
            self.assertIn(key.split("/")[1], PHYSICAL.values())
            self.assertEqual(row["observed"], old["bounds"][key]["observed"])
            self.assertEqual(row["cap_fixed"], row["cap_joint"])
            totals.update(row)
        self.assertEqual(cases["summary"], dict(totals=totals, vetoes=3, verified=126))
        self.assertEqual((totals["cap_bytes"], totals["cap_quadratic"], totals["cap_terminal"],
                          totals["historical_cut"], totals["cap_joint"], totals["observed"]),
                         (430, 449, 450, 472, 474, 520))
        raw = json.loads(gzip.decompress((FOLDER/"pilots.json.gz").read_bytes()))
        self.assertEqual(raw["failed_assumption"][-1], "AssertionError")
        self.assertEqual(raw["uncapped"][-1], "total 388 417 425 449 450 472 474 520")
        self.assertEqual(raw["capped"][-1], "total 388 417 430 449 450 472 474 520")

    def test_malformed_transcript(self):
        prior = json.loads((PRIOR/"synthetic-v5.json").read_bytes())
        raw = json.loads((FOLDER/"synthetic-v5.json").read_bytes())["raw"]
        edits = [raw+"\n", raw.replace("peak=", "last=", 1), raw.replace("price=", "price=-", 1),
                 raw.replace("lower=21", "lower=12", 1), raw.replace("mass=", "mass=999999", 1)]
        for edit in edits:
            with self.assertRaises(ValueError):
                parse(edit, prior)
