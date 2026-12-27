"""Synthetic metadata only. Never mint a production receipt from the expected routes."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import authority as a
import replay as r

HERE = Path(__file__).resolve().parent


class Gate(unittest.TestCase):
    def setUp(self):
        self.policy = policy = json.loads((HERE / "controls.json").read_bytes())
        self.index = dict(host="1" * 64, panels=[])
        self.release = dict(format="ordered-release-1", host="1" * 64, scope="full", runs=[])
        for study in ("paired", "cost", "scalar", "peer"):
            for scale in (100000, 1000000):
                role = policy["registry"]
                record = dict(study=study, scale=scale, plan="2" * 64, seal="3" * 64, audit="4" * 64)
                panel = dict(record, base=role["Main94"], candidate=role["Count94"],
                             reference=policy["reference"][str(scale)],
                             driver=policy["drivers"]["peer" if study == "peer" else "local"])
                if study == "scalar":
                    panel["earlier"] = role["Pure93"]
                if study == "peer":
                    panel["peer"] = policy["peer"]
                self.index["panels"].append(deepcopy(panel))
                jobs = list(r.jobs(study, scale))
                record["launches"] = a.commitment(jobs, (a.execution(j, policy) for j in jobs), policy)
                self.release["runs"].append(record)

    def check(self):
        a.authorize(self.index, self.policy, self.release, r.jobs)

    def test_scope(self):
        self.check()
        self.assertEqual(sum(len(list(r.jobs(p["study"], p["scale"]))) for p in self.index["panels"]), 524)
        self.index["panels"].pop()
        with self.assertRaises(ValueError):
            self.check()

    def test_agreement_within_archive_is_insufficient(self):
        for p in self.index["panels"]:
            p["base"] = p["candidate"]
        with self.assertRaises(ValueError):
            self.check()

    def test_opaque_credential_mutations(self):
        for field in ("audit", "plan", "seal", "driver"):
            panel = self.index["panels"][0]
            old, panel[field] = panel[field], "9" * 64
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check()
            panel[field] = old
        self.index["panels"][-1]["peer"]["timeout_s"] = 115.0
        with self.assertRaises(ValueError):
            self.check()

    def test_wrong_binary_under_correct_label(self):
        jobs = list(r.jobs("paired", 100000))
        routes = [a.execution(j, self.policy) for j in jobs]
        routes[0][0] = self.policy["registry"]["Pure93"]["tools"]["examples/embedded_bench"]
        self.release["runs"][0]["launches"] = a.commitment(jobs, routes, self.policy)
        with self.assertRaisesRegex(ValueError, "launch"):
            self.check()

    def test_wrong_flag_on_correct_binary(self):
        jobs = list(r.jobs("cost", 100000))
        routes = [a.execution(j, self.policy) for j in jobs]
        routes[0][1] = None
        self.release["runs"][2]["launches"] = a.commitment(jobs, routes, self.policy)
        with self.assertRaisesRegex(ValueError, "launch"):
            self.check()


if __name__ == "__main__":
    unittest.main()
