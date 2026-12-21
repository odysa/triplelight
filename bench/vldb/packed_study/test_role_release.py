"""Seal the public diagnostic and reject plausible accounting and schedule substitutions."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest

from role_checks import records
import role_release as audit


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-roles"
FIRST = ROOT / "ordinary.json.gz"
SECOND = ROOT / "boundary.json.gz"
FILES = {
    "ordinary": "2ddf55d04215ac43e21c3a4a19f1ae37662eca93364c97a56bd5e60e7b4172b4",
    "ordinary-memory": "72367a820c29e1c42bc154df9a9699c63e495578b47051dc1495a2266d18e6de",
    "boundary": "e1e554a5ce8e6f00fc4c95d967c1e3174f9111d46ae2f41a701f52df6b025044",
    "boundary-memory": "421efdb868fc78b7d45abf9454a4bc0069eda6ea02aec0a66a9ed503fa42e4df",
}


class WorkspaceRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = audit.read(FIRST)
        cls.questions = cls.data["registration"]["queries"]
        cls.rows = {(r["i"], r["arm"]): r for r in cls.data["samples"]}
        cls.replay = audit.verify(FIRST, SECOND)

    def test_seals_and_meter(self):
        for key, expected in FILES.items():
            self.assertEqual(sha256((ROOT / (key + ".json.gz")).read_bytes()).hexdigest(), expected)
        self.assertEqual(audit.digest(self.replay),
                         "ce81e7bd2c8d756f65ccaa565b91e9917a6d4f8d241b2c6153b9e1172ab6bfe0")
        for key, shape in (("ordinary", {2: 468}), ("boundary", {2: 206, 3: 1, 4: 1})):
            sample = audit.read(ROOT / (key + "-memory.json.gz"))
            reg = audit.read(ROOT / (key + ".json.gz"))["registration"]
            self.assertEqual(sample["schedule"], reg["schedule"])
            self.assertEqual(Counter(map(len, sample["observations"])), shape)
            readings = [m for process in sample["observations"] for m in process]
            self.assertTrue(all(len(pair) == 2 and min(pair) > 0 for pair in readings))
            self.assertEqual(max(x[0] for x in readings), 5505024)

    def test_panels(self):
        for label, expected in (("ordinary", (468, 318, 60, 214372, 12224105536, 5078528)),
                                ("boundary", (208, 129, 24, 84590, 5406543200, 10190336))):
            report = self.replay[label]
            self.assertEqual(report["failures"], [])
            sums = sum(report["totals"].values(), Counter())
            self.assertEqual(tuple(sums[k] for k in ("answers", "admitted", "empty", "callbacks",
                                                     "callback_sum", "rollback")), expected)
        transfer = self.replay["boundary"]
        self.assertEqual(transfer["repeat_differences"], [])
        self.assertEqual(transfer["prediction_errors"], [])
        for policy in ("fence", "hybrid"):
            empty = transfer["totals"][f"11-{policy}-both"]
            self.assertEqual((empty["guard"], empty["admitted"], empty["probes"]), (13, 0, 24397))
            complete = transfer["totals"][f"12-{policy}-both"]
            self.assertEqual((complete["guard"], complete["admitted"], complete["probes"]), (0, 12, 9343))

    def test_equivalent_routes(self):
        rows = audit.replay(self.data)
        for i in range(len(self.questions)):
            for reader in ("fence", "hybrid"):
                base = rows[i, f"256-{reader}-fixed"]
                for size in (16, 32, 64, 256):
                    tiny = rows[i, f"{size}-{reader}-both"]
                    for field in ("route", "probes", "payload", "frames", "masks", "decoded", "callbacks"):
                        self.assertEqual(tiny[field], base[field])
                    self.assertLessEqual(tiny["peak"], base["peak"])

    def test_preserve_failed_source_assumption(self):
        # The original checker took the final access as the source on selective filters.
        # Reproduce that false interpretation directly from the unchanged primary capture.
        failures = []
        for key, row in self.rows.items():
            events = records(row["events"])
            accesses = events["packed_access"]
            if events["packed_roles"] and accesses:
                prepaid = events["packed_roles"][0]["source"]
                self.assertEqual(prepaid, accesses[0]["payload_bytes"] + 12288)
                if prepaid != accesses[-1]["payload_bytes"] + 12288:
                    failures.append(key)
        self.assertEqual(len(failures), 78)
        self.assertEqual(failures[0], (2, "16-fence-both"))

    def test_reject_changed_query_or_credits(self):
        def check(row):
            spec = self.questions[row["i"]]
            audit.check(row, spec, audit.question(spec))

        bad = deepcopy(self.rows[2, "16-fence-both"])
        bad["reply"]["document"]["results"]["bindings"][0]["n"]["value"] = "0"
        with self.assertRaisesRegex(ValueError, "wrong typed bag"):
            check(bad)
        cases = [
            (2, "16-fence-both", "state=emit repeat=32", "state=emit repeat=31"),
            (2, "16-fence-split", "rollback=390656", "rollback=0"),
            (8, "16-hybrid-both", "spo=13512 sop=0 pso=0", "spo=0 sop=0 pso=13512"),
            (8, "16-hybrid-both", "packed_source state=admitted", "packed_source state=declined"),
            (1, "16-fence-fixed", "directory=640", "directory=639"),
        ]
        for i, arm, old, new in cases:
            with self.subTest(i=i, arm=arm, mutation=new):
                original = self.rows[i, arm]
                edits = [line.replace(old, new) for line in original["events"]]
                self.assertNotEqual(edits, original["events"])
                with self.assertRaises(ValueError):
                    check(dict(original, events=edits))

    def test_schedule_and_store(self):
        with self.assertRaisesRegex(ValueError, "reordered"):
            audit.replay(dict(self.data, samples=self.data["samples"][1:]))
        setup = deepcopy(self.data["setup"])
        setup["snapshot"]["files"]["pos"]["bytes"] -= 1
        with self.assertRaisesRegex(ValueError, "store provenance"):
            audit.replay(dict(self.data, setup=setup))
        with self.assertRaisesRegex(ValueError, "missing PSO pool"):
            x = audit.read(SECOND)["samples"][0]
            spec = self.questions[x["i"]]
            audit.check(dict(x, events=x["events"] + ["packed_ledger state=begin"]),
                        spec, audit.question(spec))
