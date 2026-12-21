"""Process-side checks for native streaming. No benchmark data required."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import flow_meter


def code(source, *args):
    return [sys.executable, "-B", "-c", source, *args]


class Meter(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def measure(self, sources, sink, limit=10):
        return flow_meter.run(
            self.root, sources, sink, limit, reserve=0, rss_limit=2**36, period=0.005
        )

    def test_pair(self):
        sources = {k: code(f"print('{k}')") for k in ("spo", "pos")}
        cmd = code(
            "import sys; print(input()+open(sys.argv[1]).read().strip())", "@second"
        )
        result = self.measure(sources, cmd)
        self.assertEqual(result["status"], "ok")
        self.assertEqual((self.root / "stdout").read_text(), "spopos\n")
        self.assertEqual(result["temporary_peak_sampled_bytes"], 0)
        self.assertEqual(set(result["processes"]), {"spo", "pos", "worker"})
        self.assertGreaterEqual(
            result["rss_sum_of_maxima"], result["rss_largest_process"]
        )

    def test_reader_error_is_preserved(self):
        data = self.measure(
            {"spo": code("print(12);raise SystemExit(42)")}, code("print(input())")
        )
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["processes"]["spo"]["exit_code"], 42)
        self.assertEqual(data["processes"]["worker"]["exit_code"], 0)

    def test_timeout_closes_reader_and_terminates_consumer(self):
        reader = code("import sys;sys.stdout.buffer.write(b'x'*(8<<20))")
        data = self.measure({"spo": reader}, code("import time;time.sleep(15)"), 0.10)
        self.assertEqual(data["status"], "timeout")
        self.assertEqual(set(data["processes"]), {"spo", "worker"})
        self.assertLess(data["wall_ns"], 10**10)

    def test_decline_closes_upstream(self):
        reader = code("import sys;sys.stdout.buffer.write(b'x'*(8<<20))")
        data = self.measure({"spo": reader}, code("raise SystemExit(4)"))
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["processes"]["worker"]["exit_code"], 4)

    @unittest.skipUnless(os.getenv("FLOW_TILE"), "separate streaming binary")
    def test_two_orders_and_wrong_shape(self):
        from struct import Struct

        fmt = Struct("<3Q")
        rows = [(i // 4, i % 4, (i * 7) % 13) for i in range(1027)]
        cols = sorted((p, o, s) for s, p, o in rows)
        tool = os.environ["FLOW_TILE"]
        path = self.root / "grid"
        for label, seq in [("spo", rows), ("pos", cols)]:
            (self.root / label).write_bytes(b"".join(fmt.pack(*r) for r in seq))
        for stage, feed, ok in [
            ("build", "spo", True),
            ("pos", "pos", True),
            ("spo", "spo", True),
            ("pos", "spo", False),
        ]:
            folder = self.root / (stage + feed)
            folder.mkdir()
            data = flow_meter.run(
                folder,
                {feed: ["cat", self.root / feed]},
                [tool, path, "native", stage, str(len(rows))],
                10,
                reserve=0,
                rss_limit=2**36,
            )
            self.assertEqual(data["status"], "ok" if ok else "failed")
        self.assertNotEqual(
            subprocess.run(
                [tool, path, "native", "build", "0"], capture_output=True, input=b""
            ).returncode,
            0,
        )


if __name__ == "__main__":
    unittest.main()
