"""Trace equivalence, record separations and immutable 780-cell predictions."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from .role_support import LEDGER, SOURCES, digest, parse, verify
from .role_support_checks import check_information, check_tiny
from .role_support_family import sample
from .role_support_stress import freeze


class TerminalSupport(unittest.TestCase):
    def test_frozen_reader_grid(self):
        self.assertEqual(digest(LEDGER.read_bytes()),
                         "10f68eb2f6efd2c47f6cc6330949073a49701817589f814a8df5d7d22a5c28a5")
        ledger = json.loads(LEDGER.read_bytes())
        totals = verify(ledger)

        def total(field):
            return sum(stats[field] for stats in totals.values())

        self.assertEqual(total("n"), 780)
        self.assertEqual(total("support_vs_base"), 754)
        self.assertEqual(total("last_vs_support"), 230)
        self.assertEqual(total("exhaust_vs_last"), 266)
        self.assertEqual(total("either_vs_exhaust"), 72)
        self.assertEqual(total("skipped"), 20574)
        self.assertEqual(total("credited"), 1754)
        lines = ledger["panels"]["role-skew"]["lines"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse("\n".join(lines + lines[:1]))
        with self.assertRaisesRegex(ValueError, "missing"):
            parse("\n".join(lines[:-1]))

    def test_diagonal_and_inactive_keys(self):
        self.assertEqual(check_tiny(), dict(products=12288, events=152056,
                                            end=17692, full=23512, meetings=4346))

    def test_same_degrees_many_suffixes(self):
        self.assertEqual(check_information(), dict(matrices=216, schedules=648))

    def test_symbolic_boundaries(self):
        with TemporaryDirectory() as out:
            binary = Path(out) / "support"
            subprocess.run(["rustc", "--edition=2021", "-Dwarnings", "-C", "overflow-checks=yes",
                            "-O", SOURCES[0], "-o", binary], check=True)
            runs = sample(binary)
            stamps = freeze(binary, Path(out) / "stress")
            self.assertEqual(stamps, json.loads(LEDGER.with_name("support-stress.json").read_text()))
        self.assertEqual(len(runs), 21)
        cases = {(kind, n): data for kind, n, data in runs}
        self.assertEqual(cases["support", 128]["either"], 8)
        self.assertEqual(cases["early", 128]["either"], 1048)
        self.assertEqual(cases["end", 128]["either"], 1046)


if __name__ == "__main__":
    unittest.main()
