"""Cross-check vector submission counts, including pressure and splitting boundaries."""
from collections import Counter
import gzip
from hashlib import sha256
from itertools import permutations
import json
import unittest

from check_output import RESULTS
from check_vector import Scatter, WIDTH, check
from output_schedule import Trace
from output_trial import VECTORS
from pool_model import PAGE, PAGES, pooled


class Vectors(unittest.TestCase):
    def test_every_small_completion_order_against_in_place_gather(self):
        tested = 0
        for arrival in permutations(range(6)):
            trace = Trace(arrival, (58, 390, 908, 72, 1171, 58))
            for n in (4, 5, 7):
                gathered, _ = pooled(trace, n, limit=2)
                counts = Counter()
                for mode in VECTORS:
                    emitter = Scatter(mode, n)
                    output, copied = pooled(trace, n, limit=2, store=emitter)
                    self.assertEqual(output, gathered)
                    self.assertEqual(copied["moved"], 0)
                    self.assertEqual(copied["inserted"], copied["total"])
                    self.assertEqual(emitter.pages, output["granted"])
                    self.assertEqual(emitter.requests, 2*(output["runs"] - output["direct"]))
                    counts[mode] = emitter.segments
                    tested += 1
                self.assertLessEqual(counts["adjacent"], counts["pages"])
                self.assertLessEqual(counts["preserve"], counts["pages"])
        self.assertEqual(tested, 6480)

    def test_batches_and_back_to_back_full_spans(self):
        for pages in (1, WIDTH-1, WIDTH, WIDTH+1, 2*WIDTH+1, PAGES):
            for mode in VECTORS:
                writer = Scatter(mode)
                for _ in range(2):
                    chain = []
                    writer.grow(chain, 0, PAGE*pages - 1)
                    writer.release(chain)
                batches = (pages + WIDTH - 1)//WIDTH
                self.assertEqual(writer.requests, {"pages": 2*batches, "adjacent": 1+batches,
                                                   "preserve": 2}[mode])
                self.assertEqual(writer.copies()["moved"], 0)

    def test_invalid_retry_counts(self):
        writer = Scatter("adjacent")
        chain = []
        writer.grow(chain, 0, 10)
        writer.release(chain)
        writer.grow(chain := [], 0, 20)
        writer.release(chain)
        for partial, fallback in ((-1, 0), (31, 0), (0, 3)):
            with self.assertRaises(ValueError):
                writer.expected({"runs": 1, "direct": 0}, [
                    f"pos_vector partial={partial} interrupted=0 fallback={fallback}"])

    def test_replay_and_negative_controls(self):
        folder = RESULTS / "vldb-pos-vector-v1"
        path = folder / "events.jsonl.gz"
        self.assertEqual(sha256(gzip.decompress(path.read_bytes())).hexdigest(),
                         "8b02f5e22608a331fafa751ad7a4f65986e8eec007e45916d6c796ce8f566d8a")
        report = check(path)
        self.assertEqual(report, json.loads((folder / "certificate.json").read_bytes()))
        self.assertEqual(report["summary"], json.loads((folder / "summary.json").read_bytes()))
        cases = report["cases"]
        light = cases["synthetic-v5/light-ordered"]
        self.assertGreater(light["preserve"]["vector"]["segments"],
                           light["adjacent"]["vector"]["segments"])
        inline = cases["citations-v6/local-ordered"]
        self.assertGreater(inline["preserve"]["writes"], inline["auto"]["writes"])
