"""A58R verifies disjoint exchanges and the exact zero dose."""

import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

from lane_packets import RECORD
from shift_regular import REGULAR, STRIDE, exchange, generate, patch


class Regular(unittest.TestCase):
    def test_repeated_buckets_in_either_destination_are_rejected(self):
        self.assertIsNone(exchange([1,2,3,4],[1,6,7,8]))
        self.assertIsNone(exchange([1,2,3,4],[2,5,7,8]))
        self.assertEqual(exchange([1,2,3,4],[5,6,7,8]),([2,3,4,6],[1,5,7,8]))

    def test_unrelated_lanes_may_coincide(self):
        self.assertEqual(exchange([1,2,3,4],[3,4,5,6]),([2,3,4,6],[1,3,4,5]))

    def test_patch_keeps_the_first_two_ineligible_pairs_and_every_private_edge(self):
        data=bytearray()
        for i,hot in enumerate(([1,2,3,4],[1,2,3,4],[1,2,3,4],
                                [1,6,7,8],[2,5,7,8],[5,6,7,8])):
            for x in [*hot,*range(100,106)]:
                data.extend(RECORD.pack(i+1,123,x))
        prior=bytes(data)
        patch(data,1)
        source=list(RECORD.iter_unpack(prior))
        current=list(RECORD.iter_unpack(data))
        self.assertEqual([r[:2] for r in source],[r[:2] for r in current])
        self.assertEqual(sorted(r[2] for r in source),sorted(r[2] for r in current))
        self.assertEqual(current,sorted(set(current)))
        for i in range(6):
            start=i*STRIDE+(4*RECORD.size if i in (2,5) else 0)
            self.assertEqual(prior[start:(i+1)*STRIDE],data[start:(i+1)*STRIDE])

    def test_zero_dose_reproduces_a53(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"source"
            receipt=generate("exchange-0",path)
            self.assertEqual(receipt["regular"],REGULAR)
            self.assertEqual(sha256(path.read_bytes()).hexdigest(),REGULAR)


if __name__=="__main__":
    unittest.main()
