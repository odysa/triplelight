"""Exercise direct reverse lookup pricing and reject unsupported projections."""
import copy
import gzip
import json
import unittest

import directory_cost as model


class DirectoryCost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc = json.loads(gzip.decompress(model.RECEIPT.read_bytes()))
        cls.starts = {s["arm"]: s for s in doc["starts"] if s["trial"] == 0}
        cls.queries = model.full_packet.packet("target")["queries"]

    def test_closed_packet(self):
        plans = model.replay(self.starts, self.queries)
        size, solo = plans["solo-model"]
        self.assertEqual(size, 597_994_970)
        self.assertEqual(len(solo), 697)
        self.assertEqual(sum(solo), 430_355_232)
        # A hit reads the same compressed payload. A miss pays one lookup.
        self.assertEqual(solo[430], plans["D-lists"][1][430] - 16)
        self.assertEqual(solo[576], plans["fixed"][1][576] + 16)
        self.assertEqual(solo[533], plans["fixed"][1][533])

    def test_miss_accounting(self):
        starts = copy.deepcopy(self.starts)
        starts["D-tier"]["proof"]["log"][577]["read_bytes"] += 16
        with self.assertRaisesRegex(ValueError, "miss changed"):
            model.replay(starts, self.queries)

    def test_reject_multiple_demanded_lists(self):
        starts = copy.deepcopy(self.starts)
        events = starts["D-lists"]["proof"]["log"]
        other = next(d["po"] for d in events[1]["extra"]["lists"]
                     if d["subjects"] != 2_975_397)
        queries = list(self.queries)
        queries[267] = {"count": [3, other]}
        with self.assertRaisesRegex(ValueError, "exactly one"):
            model.replay(starts, queries)


if __name__ == "__main__":
    unittest.main()
