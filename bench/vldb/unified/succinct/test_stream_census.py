"""Guard the conditional byte ceiling against swapped evidence or changed formulas."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from stream_census import bound, census, PINS, report


class Census(TestCase):
    def test_archived_budget(self):
        actual = report()
        frozen = Path(__file__).with_name("results") / "stream-a63" / "census.json"
        self.assertEqual(actual, json.loads(frozen.read_text()))
        self.assertEqual(actual["census"]["image_bytes"], 8_957_254_840)
        self.assertEqual(actual["census"]["sweep_bytes"], 10_028_607_920)
        self.assertGreater(actual["headroom_bytes"], 6_000_000_000)
        self.assertEqual(actual["unknown_objects_and_groups_image_bytes"], 14_430_974_168)

    def test_fail_closed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / next(iter(PINS))
            path.parent.mkdir()
            path.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "vldb-wave48/import"):
                census(root)
        for dims in [(25, 1, 1, 26, 1), (25, 1, 1, 0, 1), (25, 5, 3, 2, 4)]:
            with self.assertRaises(ValueError):
                bound(*dims)

    def test_monotone_in_support_caps(self):
        for o in [31, 32, 33, 63, 64, 65, 511, 512, 513, 65535, 65536]:
            for m in [1, 64, 512, 65536]:
                a = bound(65537, 1, 1, o, m)
                b = bound(65537, 1, 1, o+1, m+1)
                self.assertLessEqual(a["image_bytes"], b["image_bytes"])
                self.assertLessEqual(a["sweep_bytes"], b["sweep_bytes"])
