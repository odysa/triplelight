"""Price access, execution and stable repeats on one weighted request per image."""

import gzip
import json
import unittest

from .cache_audit import DATA, STORE, check_repeat, verify
from .integrated import checksum


def unpack(path, digest):
    raw = path.read_bytes()
    if checksum(raw) != digest:
        raise ValueError("archive pin")
    return json.loads(gzip.decompress(raw))


class CacheLedger(unittest.TestCase):
    def data(self):
        return unpack(DATA, "7c4fa6d31412d8129cd2ca7b9b008beb61187aeb381e26cade5e68d08fc66ffe")

    def test_full_repeat(self):
        before = self.data()
        after = unpack(STORE / "cache-repeat.json.gz",
                       "4a3c2853cd18ff2123100573678ee1f99308e5f745bd3f96395d8ad2eeee4f2c")
        check_repeat(before, after)
        x = verify(before)
        self.assertEqual(sum(r["answers"] for r in x["summary"].values()), 384)
        self.assertEqual(x["frontier"][x["primary"]], ["shared/cursor"])
        self.assertEqual(x["summary"]["auto"]["Declined"], 4)
        after["samples"]["original-32-shared-stream"]["stdout"] = ""
        with self.assertRaisesRegex(ValueError, "non-clock"):
            check_repeat(before, after)

    def test_denied_or_missing_witness(self):
        data = self.data()
        slot = data["samples"]["original-512-shared-packed"]
        source = slot["stderr"]
        slot["stderr"] = source.replace("packed_intersection inputs=3", "unexpected")
        with self.assertRaisesRegex(ValueError, "unconfirmed activation"):
            verify(data)
        slot["stderr"] = source
        slot["events.jsonl"] = slot["events.jsonl"].replace('"meeting"', '"unsupported"')
        with self.assertRaisesRegex(ValueError, "paid events"):
            verify(data)


if __name__ == "__main__":
    unittest.main()
