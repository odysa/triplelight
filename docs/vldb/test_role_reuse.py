"""Replay competing witness policies without a native image."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .role_reuse import PACKET, compare, compile_profiler, execute, verify
from .role_reuse_checks import audit, witnesses
from .role_reuse_family import freeze
from .role_support import SOURCES, parse, run
from .role_support_family import graph, write


class Membership(unittest.TestCase):
    def test_all_cuts(self):
        self.assertEqual(audit(), dict(cuts=3898632, meeting=2283592, first_loses=1296,
                                      holes=24752, counts=16416, aliases=2448, decreases=192))

    def test_threshold_family(self):
        self.assertEqual(witnesses(4, 5), 625)

    def test_registered_forecast(self):
        summary = verify(json.loads(PACKET.read_bytes()))
        self.assertEqual(summary["cases"], 780)

    def test_adversaries(self):
        import subprocess
        with TemporaryDirectory() as temp:
            root = Path(temp)
            before, after = root / "before", root / "after"
            subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C",
                            "overflow-checks=yes", SOURCES[0], "-o", before], check=True)
            compile_profiler(after)
            self.assertEqual(freeze(before, after, root / "sample"),
                             json.loads(PACKET.with_name("reuse-stress.json").read_bytes()))
            for kind in ("support", "early", "end"):
                rows, left, right = graph(8, kind)
                path = root / kind
                write(rows, path)
                q = dict(left=[[x, 1] for x in left], right=[[y, 1] for y in right], predicate=0)
                for arm in ("role", "joint"):
                    ref = parse(run(before, path, arm == "joint", q))
                    data = compare(execute(after, path, arm, q), ref, arm == "joint")
                    self.assertEqual(len(data), 30)


if __name__ == "__main__":
    unittest.main()
