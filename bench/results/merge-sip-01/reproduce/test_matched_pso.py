"""Offline correctness checks for matched_pso.py."""

import io
import itertools
import json
import unittest
from collections import Counter

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import matched_pso as fixture


class MatchedPSO(unittest.TestCase):
    def test_every_pair_from_the_generated_triples(self):
        for layout in ("dense", "skew", "mixture"):
            with self.subTest(layout=layout):
                triples = fixture.triples(layout)
                seed = next(triples)
                self.assertEqual(seed, ("urn:tl:s00000", "urn:tl:P", "urn:tl:o000000"))
                drives = {}
                for index in range(32_768):
                    s, q, dummy = next(triples)
                    self.assertEqual(s, f"urn:tl:s{index:05d}")
                    self.assertIn(q, ("urn:tl:Q0", "urn:tl:Q1", "urn:tl:Q2", "urn:tl:Q3"))
                    self.assertEqual(dummy, "urn:tl:dummy")
                    drives[s] = int(q[-1])
                self.assertEqual(Counter(drives.values()), {j: 8192 for j in range(4)})

                actual = [bytearray() for _ in range(4)]
                previous = ""
                count = 0
                for s, p, o in itertools.chain([seed], triples):
                    self.assertEqual(p, "urn:tl:P")
                    self.assertGreaterEqual(s, previous)
                    self.assertEqual(o, f"urn:tl:o{count:06d}")
                    actual[drives[s]].extend(f"{s}\t{o}\n".encode("ascii"))
                    previous = s
                    count += 1
                self.assertEqual(count, 163_840)
                for phase, bag in enumerate(actual):
                    self.assertEqual(len(bag), 1_187_840)
                    self.assertTrue(bag == fixture.expected_bytes(layout, phase))

    def test_result_validation(self):
        buf = io.StringIO()
        fixture.emit_expected("mixture", 2, buf)
        payload = buf.getvalue().encode("utf-8")
        first = fixture.verify("mixture", 2, payload)
        self.assertEqual(first["rows"], 40_960)
        body = json.loads(payload)
        body["head"]["vars"].reverse()
        rows = body["results"]["bindings"]
        rows.reverse()
        self.assertEqual(first, fixture.verify("mixture", 2, json.dumps(body).encode()))

        # One substitution preserves the count while changing multiplicity.
        rows[0] = rows[1]
        with self.assertRaisesRegex(ValueError, "bag differs"):
            fixture.verify("mixture", 2, json.dumps(body).encode())
        with self.assertRaisesRegex(ValueError, "bag differs"):
            fixture.verify("mixture", 3, payload)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            fixture.verify("mixture", 2, payload.replace(b'"s":', b'"s":null,"s":', 1))
        with self.assertRaisesRegex(ValueError, "IRI"):
            fixture.verify("mixture", 2, payload.replace(b'"uri"', b'"literal"', 1))
        with self.assertRaisesRegex(ValueError, "IRI"):
            fixture.verify("mixture", 2, payload.replace(b'urn:tl:o', b'urn:tl:o-', 1))


if __name__ == "__main__":
    unittest.main()
