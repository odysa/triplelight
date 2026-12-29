"""Offline cross-checks of the frozen inputs and the separate replay."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent / "strictkit"))
import packet
import suite
import truth
import verify
from metrics import Ledger, Tables


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = packet.load("02")

    def test_generated_strict(self):
        for profile, scale, n in (("small", 1, 0), ("expanded", 8, 0), ("control", 1, 32768)):
            base = "registration/" + profile + "/plan/"
            graph, cases = suite.prepare(scale, n)
            self.assertEqual(graph, self.files[base + "graph.nt"].encode())
            self.assertEqual(suite.wire(cases), self.files[base + "cases.json"].encode())

    def test_warshall(self):
        for mask in range(512):
            edges = {(i // 3, i % 3) for i in range(9) if mask & (1 << i)}
            closure = set(edges)
            for m in range(3):
                closure |= {(a, b) for a, x in closure for y, b in closure if x == y == m}
            self.assertEqual(truth.returns(edges), {a for a, b in closure if a == b})

    def test_body(self):
        case = dict(expected=["_:a", "_:a", "_:b"], order=True)

        def reply(names):
            return json.dumps(
                dict(
                    head=dict(vars=["x"]),
                    results=dict(bindings=[{"x": dict(type="bnode", value=n)} for n in names]),
                )
            )

        self.assertEqual(truth.response(case, reply("rrq")), 3)
        for bad in ("rr", "rqr", "rrr", "abc"):
            with self.assertRaises(ValueError):
                truth.response(case, reply(bad))
        self.assertEqual(truth.response(dict(case, order=False), reply("rqr")), 3)

    def test_capture_mutations(self):
        prefix = "trial/small/run/001/"
        source = packet.index(self.files["replay/source.sha"])
        plan = packet.decode(self.files["registration/small/plan/plan.json"])
        cases = packet.decode(self.files["registration/small/plan/cases.json"])
        start = packet.decode(self.files["trial/small/run/start.json"])
        bodies = {
            k.split("/")[-1]: v for k, v in self.files.items() if k.startswith("trial/small/run/bodies/")
        }

        def replay(files, bodies):
            verify.session(
                files,
                "trial/small/run/",
                plan["schedule"][0],
                start["pin"],
                plan,
                cases,
                Ledger("strict", "small", Tables()),
                source,
                start["output"] + "/store",
                0,
                bodies,
                {},
            )

        replay(self.files, bodies)
        for file, search, replacement in (
            ("stderr", "mode=compact", "mode=packed "),
            ("launch.json", "TL_PATH_UNION_TRACE", "SHADOW"),
            ("receipt.json", '"safe":true', '"safe":false'),
            ("samples.jsonl", "acyclic", "dense"),
        ):
            key = prefix + file
            altered = self.files[key].replace(search, replacement, 1)
            with self.assertRaises(ValueError):
                replay({**self.files, key: altered}, bodies)
        with self.assertRaises(ValueError):
            replay(self.files, {k: v + " " for k, v in bodies.items()})

    def test_pressure_cannot_score(self):
        first = packet.decode(self.files["trial/pressure/run/003/launch.json"])["job"]
        case = packet.decode(self.files["registration/pressure/plan/cases.json"])["pressure_empty"]
        event = next(
            x + "\n"
            for x in self.files["trial/pressure/run/003/stderr"].splitlines()
            if "candidates=32768 " in x
        )
        self.assertEqual(verify.trace(first, case, "pressure_empty", event, 1)["status"], "declined")
        with self.assertRaises(ValueError):
            verify.trace(first, case, "pressure_empty", event.replace("declined", "accepted"), 1)


if __name__ == "__main__":
    unittest.main()
