"""Recheck generated chain controls and prices on the public receipt."""

from collections import Counter
from pathlib import Path
from unittest import TestCase

from . import chain_fixture as fixture, chain_predict as costs, charge, experiment
from audit_pack import sha, uint
from factor_compressed_receipts import read
from factor_compressed_trials import order
from factor_diagnostic import encoded
from factor_panel import LOADER
from prepare import digest

FOLDER = Path(__file__).resolve().parents[3] / "bench/results/wd-chain"


class Generated(TestCase):
    def test_replication_receipt(self):
        expected = fixture.expectations()
        self.assertEqual(read(FOLDER / "fixture.json"), expected)
        observation = read(FOLDER / "calibration.json")
        self.assertEqual(observation["worker"]["revision"], "95abebae96eaef164df374dae41237e50dbc41fe")
        source = observation["source"]
        self.assertEqual(source["loader"]["revision"], LOADER)
        self.assertEqual(source["graph"], expected["graph"])
        self.assertEqual(source["triples"], expected["triples"])
        self.assertEqual(set(source["files"]), {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"})
        for pin in (observation["worker"], source["loader"], *source["files"].values()):
            self.assertTrue(sha(pin["sha256"]))
        _, items = fixture.corpus()
        rows = observation["attempts"]
        self.assertEqual(len(rows), 90)
        self.assertEqual(digest(encoded(rows)), observation["transcript"])
        self.assertEqual(observation["answers"], Counter(r["answer"] for r in rows))
        lookup = {}
        for (_, tag, job), row in zip(order(items, fixture.MODES), rows, strict=True):
            self.assertEqual([tag, job.key], [row["mode"], row["case"]])
            self.assertEqual((row["answer"], row["status"], row["shutdown"]), ("match", "ok", "complete"))
            self.assertTrue(uint(row["peak"]))
            if tag == "off":
                self.assertEqual((row["route"], row["work"]), ("off", None))
                continue
            self.assertEqual(row["route"], "accepted")
            charge.check(tag, row["work"])
            lookup[job.key, tag] = row["work"]
        self.assertTrue(any(lookup[j.key, "packed"]["root_requests"] for j in items))
        prices = {j.key: charge.coupled(*(lookup[j.key, tag] for tag in experiment.PRIMARY)) for j in items}
        self.assertEqual(observation["prices"], prices)
        predictions = read(FOLDER / "probes.json")
        self.assertEqual(costs.predict_blocks(), predictions)
        self.assertEqual(costs.verify(rows), predictions)


class Prices(TestCase):
    def test_total_and_adverse_cases(self):
        observation = read(FOLDER / "calibration.json")
        prices = observation["prices"]

        def amounts(omit=()):
            return tuple(sum(v[col] for k, v in prices.items() if k not in omit)
                         for col in ["root", "reverse", "race", "minimum", "shared"])

        self.assertEqual(amounts(), (1432, 1081, 582, 416, 236))
        self.assertEqual(amounts({"many_owners", "rare", "two_light"}), (389, 545, 550, 388, 221))
        self.assertEqual(amounts({"heavy"}), (1173, 691, 195, 157, 105))
        for name, wins, losses in (("root", 2, 11), ("reverse", 4, 5), ("minimum", 0, 11)):
            self.assertEqual(sum(r["race"] < r[name] for r in prices.values()), wins)
            self.assertEqual(sum(r["race"] > r[name] for r in prices.values()), losses)

    def test_root_source_accounting(self):
        observation = read(FOLDER / "calibration.json")
        lookup = {(a["case"], a["mode"]): a for a in observation["attempts"]}
        delta = Counter()
        for case in observation["prices"]:
            base, packed = [lookup[case, tag]["work"] for tag in ("chain-race", "packed")]
            for name in base:
                if name not in ("root_requests", "root_keys", "seeks"):
                    self.assertEqual(base[name], packed[name])
                delta[name] += packed[name] - base[name]
            self.assertEqual(base["seeks"] - packed["seeks"], packed["root_requests"] + packed["root_keys"])
            for tag in (*experiment.PRIMARY, "packed"):
                row = lookup[case, tag]
                self.assertEqual(row["peak"], row["work"]["descriptor_bytes"])
        self.assertEqual(delta, Counter(root_keys=90, root_requests=16, seeks=-106))
