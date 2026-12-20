from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess
import unittest
from random import Random

from ..oracle.cut import Certificate, minimum, _Flow
from ..oracle.graph import Graph, LimitExceeded
from ..oracle.replay import simulate
from .disk import Neighbors
from .flow import Checked, verify
from .refine import Budget, assess


class Proposals(unittest.TestCase):
    def test_reject_invalid_flows(self):
        network = _Flow()
        s, a, b, t = (network.node() for _ in range(4))
        network.arc(s, a, 1)
        network.arc(s, b, 1)
        network.arc(a, b, 1)
        network.arc(b, t, 1)
        network.arc(a, t, 1)
        for bad in ([1], [0] * 5, [2, 0, 1, 1, 1], [1, 1, 1, 1, 0], [True, 1, 0, 1, 1], [1, 0, 1, 1, 0]):
            with self.assertRaises(ValueError):
                verify(network, s, t, bad)
        result = verify(network, s, t, [1, 1, 0, 1, 1])
        self.assertEqual(result, network.cut(s, t))

    @unittest.skipUnless(shutil.which("rustc"), "need rustc for optional acceleration")
    def test_native_cut_matches_reference(self):
        rng = Random(8134)
        with TemporaryDirectory() as tmp:
            binary = Path(tmp) / "flow"
            subprocess.run(
                [
                    "rustc",
                    "--edition",
                    "2024",
                    "-D",
                    "warnings",
                    str(Path(__file__).with_name("flow.rs")),
                    "-o",
                    str(binary),
                ],
                check=True,
            )
            for n in range(25):
                table = {
                    (i, j): Certificate.witnesses(
                        rng.randrange(1, 100),
                        rng.randrange(1, 100),
                        [(rng.randrange(1, 40), rng.randrange(1, 40)) for _ in range(4)],
                    )
                    for i in range(n)
                    for j in range(n)
                    if rng.random() < 0.5
                }
                self.assertEqual(minimum(table, solver=Checked(binary)), minimum(table))


class Limits(unittest.TestCase):
    def test_truncation(self):
        g = Graph(range(5), [(0, 1), (1, 2), (2, 3), (3, 4)])
        trace = simulate(g, [(0, 4)], True, False, "meeting")
        r = assess(g, trace, Budget(intersections=0))
        self.assertEqual(r["intersection_checks"], 0)
        self.assertEqual(r["stopped"], "meeting_probes")
        self.assertIsNone(r["ratio"])
        self.assertEqual(r["history"], [])
        for kw in [dict(events=0), dict(pairs=0)]:
            with self.assertRaises(LimitExceeded):
                assess(g, trace, Budget(**kw))
        for kw in [dict(passes=0), dict(events=True), dict(pairs=-1)]:
            with self.assertRaises(ValueError):
                assess(g, trace, Budget(**kw))

    def test_bad_pages(self):
        for page in [[1], [1, 0, 2], [3, 0, 2, 1], [2, 5, 5], [-1]]:
            with self.assertRaises(ValueError):
                Neighbors("f", 0, lambda _: page)
        for last in [[128], [129, 127]]:
            replies = iter([[129, *range(128)], last])
            neighbors = Neighbors("r", 42, lambda _: next(replies))
            with self.assertRaises(ValueError):
                _ = neighbors[128]


class Evidence(unittest.TestCase):
    def test_reject_tampering(self):
        import copy
        import json
        from .capture import REFERENCE, reference
        from .report import validate

        file = REFERENCE.parents[1] / "crj-prefixes" / "expanded.jsonl"
        from .measure import WIDE

        row = json.loads(file.read_text().splitlines()[1])
        expected = reference()["answers"][row["id"]]
        validate(row, WIDE, expected)
        for mutate in [
            lambda r: r.update(events=r["events"] + 2),
            lambda r: r.update(typed=None),
            lambda r: r["bound"].update(ratio="2"),
            lambda r: r["bound"]["history"][1].update(lower=1),
            lambda r: r["bound"]["history"][1].update(extra_events=r["events"]),
        ]:
            tampered = copy.deepcopy(row)
            mutate(tampered)
            with self.assertRaises(ValueError):
                validate(tampered, WIDE, expected)
