"""Keep both fixed schedules, including the two erroneous call-count predictions."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest

import role_payload_release as audit


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-payload"
ARCHIVES = {
    "primary": "6fb098f6dd60b3c9ca2a17679882644c1782b5657bdbb30859c956bfe4fb8eb8",
    "primary-host": "15a6d0449a9a028e9ed02dd33477b802d801189c5bbacd833b81ae93588d88d1",
    "transfer": "9910d1f4629c56d224f4731857e6362d369e9a2e785bbc999af4e73af8a2bb1f",
    "transfer-host": "ce225c6bd83161de20155cd210cd73c9bb1168138e87ffd3369415dcef80b905",
}
REPORTS = {
    "primary": "86df701902fceb6411ae7b7a5a83e82ee91ffb05755b9e013a296a8e9f5d76b2",
    "transfer": "c7c535430b177ac19a7ff1b64e7cd42080281a69b06c66ab33518ce0fd686c52",
}


class Receipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = {name: audit.read(ROOT / (name + ".json.gz")) for name in ARCHIVES}
        cls.reports = {}
        for name in REPORTS:
            rows = cls.data[name]
            report = audit.summarize(rows)
            report["host"] = audit.observations(rows, cls.data[name + "-host"])
            cls.reports[name] = report

    def test_inputs_and_replay(self):
        for name, expected in ARCHIVES.items():
            self.assertEqual(sha256((ROOT / (name + ".json.gz")).read_bytes()).hexdigest(), expected)
        self.assertEqual(self.data["primary"]["setup"], self.data["transfer"]["setup"])
        setup = self.data["primary"]["setup"]
        self.assertEqual(setup["worker"]["sha256"],
                         "13ccc392f80ff2baa23de3a7442ce3cf432eb057db2cae0905ea8c082bd5317c")
        self.assertEqual(setup["snapshot"]["loader"]["sha256"],
                         "3c0990ebc4b63d1e9ae0fd407e9b875d874724e9e98f6138a7a6866ebaa50532")
        for name, digest in REPORTS.items():
            self.assertEqual(audit.digest(self.reports[name]), digest)
        arm = "11-fence-owners-span-partial"
        self.assertEqual(self.reports["primary"]["predictions"], [
            [(6, arm, 0), {"pos_reads": [[6, 6], 7]}],
            [(6, arm, 1), {"pos_reads": [[2, 2], 3]}],
        ])
        self.assertEqual(self.reports["transfer"]["predictions"], [])

    def test_all_root_callbacks_and_both_process_endpoints(self):
        for name, expected in (("primary", (546, 254, 48, 176286, 2012564352)),
                               ("transfer", (144, 68, 36, 53436, 415915792))):
            result = self.reports[name]
            self.assertEqual(result["failures"], [])
            totals = sum(result["totals"].values(), Counter())
            keys = ("answers", "accepted", "empty", "callbacks", "callback_sum")
            self.assertEqual(tuple(totals[k] for k in keys), expected)
            self.assertEqual(totals["max_spill"], 0)
            host = sum(result["host"].values(), Counter())
            self.assertEqual((host["observed"], host["samples"]), (expected[0], 2 * expected[0]))

    def test_transfer_cost_and_crossover(self):
        totals = self.reports["transfer"]["totals"]
        for policy, extra in (("fence", 96034), ("hybrid", 22125)):
            arm = f"11-{policy}-owners-span-edges"
            cold, warm = totals[arm + "-cold"], totals[arm + "-warm"]
            self.assertEqual([cold["bytes_" + k] for k in ("win", "tie", "loss")], [2, 20, 2])
            self.assertEqual([cold["reads_" + k] for k in ("win", "tie", "loss")], [10, 13, 1])
            self.assertEqual((cold["bytes"], cold["reads"], warm["bytes"]), (183200, 241, extra))
            self.assertEqual((cold["max_peak"], cold["max_callback_peak"]), (97452, 97452))
            self.assertEqual(98304 - cold["max_directory"] // 3 - cold["max_peak"], 76)
            self.assertGreater(cold["bytes"] + warm["bytes"], totals["11-cursor-raw-cold"]["bytes"])

    def test_refuse_unpaired_observations_and_invalid_slots(self):
        recent = self.data["transfer"]
        with self.assertRaisesRegex(ValueError, "mismatched host"):
            audit.observations(recent, self.data["primary-host"])
        bad = deepcopy(recent["pairs"][0])
        bad["samples"][0]["events"] = [
            e for e in bad["samples"][0]["events"] if not e.startswith("role_io slot=3 ")
        ]
        with self.assertRaisesRegex(ValueError, "missing physical slot"):
            audit.summarize(dict(recent, pairs=[bad, *recent["pairs"][1:]]))
