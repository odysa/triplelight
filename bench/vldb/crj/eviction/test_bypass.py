"""Check fixed-order lower-bound inputs without running a controller."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import unittest

from .bypass import Family
from .bypass_checks import _Comparator
from .sweep_cache import _core, _expand, _offline, _tail


LEDGER = Path(__file__).resolve().parents[3] / "results/crj-eviction/bypass.jsonl"


class FixedWorkloads(unittest.TestCase):
    def test_anchor_counts_and_closed_form(self):
        for row in map(json.loads, LEDGER.read_bytes().splitlines()):
            n = row["n"]
            family = Family(n)
            m, g, q = 16 * n + 10, 2 * n + 2, 7 * n + 5
            r = m + 3
            self.assertGreaterEqual(q, 3 * g + 1)
            self.assertEqual(len(family.anchors[0]), r + (m - 2) * (r - g - q) + 8 * g * n)
            self.assertEqual(len(family.anchors[1]), r + (m - 2) * q + 8 * g * n)
            self.assertEqual(row["optimum"], r * m + len(family.anchors[0]) + 1)
            self.assertEqual((row["k"], row["h"]), (r * (m + 1) - 1, r * (m - 1) + 2))
            phases = row["phases"]
            total = phases["setup"]["events"] + phases["passes"]["events"]
            expected = (r * m * (m + 1) // 2 + (r - 1) * m +
                        n * n * ((2 * r - 1) * m - 1) - n * n // 2 * (r - 1))
            self.assertEqual(total, expected)
            self.assertGreaterEqual(total, n * n * (m - 1) * (2 * r - 1))

    def test_ordinary_matching_is_exact(self):
        n = 4
        copies = 12
        prefix = _expand(_core(n), copies)
        tail = _expand(_tail(n), copies)
        self.assertEqual(_offline(prefix + tail, n, copies, 98), 156)
        with self.assertRaisesRegex(ArithmeticError, "matching"):
            _offline(prefix + tail[:-1], n, copies, 98)

    def test_explicit_fifo_calendar_and_order_hashes(self):
        with LEDGER.open() as source:
            ledger = json.loads(next(source))
        family = Family(4)
        offline = _Comparator(family)
        for name, stream, check in (("setup", family.setup(), offline.setup),
                                    ("passes", family.passes(), offline.anchor),
                                    ("tail", family.tail(), offline.tail)):
            result = ledger["phases"][name]
            digest = sha256()
            for count, (s, t) in enumerate(stream, 1):
                digest.update(struct.pack("<QQ", s, t))
                check(s, t)
            self.assertEqual((count, digest.hexdigest()), (result["rows"], result["sha256"]))
            if name == "setup":
                offline.keep()
        offline.finish(ledger["optimum"])
        self.assertEqual(family.optimum, 8544)

    def test_missing_anchor_is_not_a_witness(self):
        family = Family(4)
        offline = _Comparator(family)
        with self.assertRaisesRegex(ArithmeticError, "offline service"):
            offline.anchor(family.size.dummy + 1, 0)
        with self.assertRaisesRegex(ValueError, "even"):
            Family(3)
