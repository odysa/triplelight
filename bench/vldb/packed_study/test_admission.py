"""Differential probes for the standalone pressure and admission controller."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from admission_inputs import encode
from admission_model import policy
from admission_replay import parse
from check_admission import verify
from output_schedule import ENTRY, Trace
from pool_model import SLOTS


def interleaved(chains, length, body):
    n = chains*length
    return Trace(tuple(i%length*chains+i//length for i in range(n)),
                 tuple(ENTRY+body(i) for i in range(n)))


class Pressure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.exe = Path(temp.name)/"replay"
        subprocess.run(["rustc", "--edition", "2024", "-O", "-D", "warnings",
                        Path(__file__).with_name("buffer_replay.rs"), "-o", cls.exe], check=True)

    def replay(self, trace, inline=True):
        rows = 256*len(trace.sizes)
        args = self.exe, str(rows), "--admission-inline" if inline else "--admission"
        output = subprocess.run(args, input=encode(trace), capture_output=True, check=True)
        self.assertEqual(output.stderr, b"")
        raw = output.stdout.decode("ascii")
        forecasts = parse(raw, rows, inline)
        for cases in forecasts.values():
            verify(cases, trace)
        with self.assertRaises(ValueError):
            parse(raw+"extra", rows, inline)
        with self.assertRaises(ValueError):
            parse(raw.replace("calls=", "calls=-", 1), rows, inline)
        return forecasts["inline"]

    def test_terminal_width_and_elapsed_wait(self):
        trace = Trace((0, 2, 4, 1, 3), (63, 64, 65, 66, 67))
        for name, delta in (("area", 64+58), ("step", 64+58+63),
                            ("two", 64+65+116+63+64), ("future", 64+65+58+63+64)):
            score, extended = policy(trace, name, 2, 1, 0)
            self.assertEqual(score, (63*delta, 2, 2))
            self.assertEqual(extended, name in ("two", "future"))
        self.replay(trace, inline=False)

    def test_singleton_and_oversize(self):
        single = self.replay(Trace((0,), (63,)))
        for row in single.values():
            self.assertEqual((row["runs"], row["calls"], row["grants"]), (1, 4, 0))
        long = self.replay(interleaved(1, 60, lambda _: 6171))
        self.assertEqual(long["two1"]["oversized"], 1)
        self.assertEqual(long["two1"]["inspected"], 0)

    def test_admission_on_the_last_free_slot(self):
        plans = self.replay(interleaved(SLOTS+1, 2, lambda _: 27))
        self.assertEqual(plans["size0"]["pressure"], 1)
        self.assertEqual(plans["size1"]["bypass"], 1)
        self.assertEqual(plans["size1"]["inserted"]+63, plans["size0"]["inserted"])
        self.assertEqual(plans["next1"], plans["size1"])

    def test_mixed_page_pressure_and_terminal_guard(self):
        trace = interleaved(22, 11, lambda i: (27, 512, 6171)[i%3])
        plans = self.replay(trace)
        self.assertTrue(all(row["pressure"] > 0 for row in plans.values()))
        self.assertGreater(plans["two1"]["second"], 0)
        self.assertLess(plans["two1"]["second"], plans["two1"]["inspected"])
        self.assertEqual(plans["size0"]["active"], 22)
