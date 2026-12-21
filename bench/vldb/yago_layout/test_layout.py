"""Small, independent fixtures for lexical rank checks, donor accounting and the selection gate."""

from hashlib import sha256
from itertools import product
import struct
import unittest

from geometry import logical, projected, selection, v5_bytes
from layout_grid import EXTRA, MATRIX, flags, order, policy
from terms import dictionary


def one_block(words, initial=1):
    payload = b"\0\2\0" + bytes([128 + initial] + [128] * 7 + [16]) + b"\0\3<a>\1\1\2b>"
    folder = struct.pack("<IQII", 1, 8, len(payload), 8) + struct.pack(">Q", (1 << 60) + initial + 1)
    folder += struct.pack("<I", len(words)) + words + sha256(payload).digest()
    header = b"RDFDID04"
    return header + payload + folder + struct.pack("<Q", len(folder)) + sha256(header + folder).digest()


class Layout(unittest.TestCase):
    def test_all_factors_and_complement_order(self):
        self.assertEqual(set(MATRIX), {"".join(k for bit, k in zip(bits, "ASTR") if bit) or "base"
                                       for bits in product([0, 1], repeat=4)})
        self.assertEqual(flags("ASTR"), policy()["build"])
        self.assertEqual(flags("base"), {})
        self.assertEqual(order("compact"), order("expanded")[::-1])
        self.assertEqual(len(set(order("compact"))), len(MATRIX + EXTRA))
        self.assertNotIn("TL_POS_CALL_BYTES", flags("ATR-free"))
        self.assertEqual(flags("TR-zero")["TL_POS_CALL_BYTES"], "0")
        self.assertEqual(flags("ATR-scatter")["TL_SHARED_POS"], "transpose")
        with self.assertRaises(ValueError):
            flags("unregistered")

    def test_canonical_ranks_and_last_fence(self):
        words = [b"<a>", b"<b>"]
        self.assertEqual(dictionary(one_block(b"<b>", 0), words)["kinds"]["iri"]["terms"], 2)
        # IDs 1 and 2 have a missing ordinal 0 in this second fixture.
        data = one_block(b"<b>")
        with self.assertRaisesRegex(ValueError, "term ID differs"):
            dictionary(data, words)
        with self.assertRaisesRegex(ValueError, "coverage"):
            dictionary(data, [b'"literal"', *words])
        with self.assertRaisesRegex(ValueError, "fence"):
            dictionary(one_block(b"<other>"), [b'"literal"', *words])

    def test_permutation_streams_and_partial_last(self):
        rows = sorted([(i + 1, 9, 5) for i in range(257)])
        target = logical(rows)
        self.assertEqual(target["intervals"], [[0, 0, 256, 283], [1, 256, 1, 27]])
        for perm, proof in target["hashes"].items():
            indices = tuple("spo".index(c) for c in perm)
            expected = sorted(tuple(row[i] for i in indices) for row in rows)
            self.assertEqual(proof, sha256(b"".join(struct.pack("<QQQ", *t) for t in expected)).hexdigest())
        self.assertEqual(logical(sorted([(3, 8, 2), (4, 7, 3)]))["intervals"], [])
        self.assertEqual(v5_bytes([(1, 1 << 60, 1), (1, 3 << 60, 1)]), 28)

    def test_unpriced_zero_positive_and_oversized(self):
        intervals = [[0, 1, 256, 150], [1, 257, 256, 101], [2, 513, 1, 27]]
        sizes = [40, 40, 40]
        def reasons(debit):
            return [r[-1] for r in selection(intervals, sizes, debit)]
        self.assertEqual(reasons(None), ["selected"] * 3)
        self.assertEqual(reasons(0), ["selected", "donor_charge", "raw_cap"])
        self.assertEqual(reasons(48), ["selected", "donor_charge", "raw_cap"])
        self.assertEqual(reasons(49), ["call_charge", "donor_charge", "raw_cap"])
        with self.assertRaises(ValueError):
            list(selection(intervals, [40], 0))

    def test_donors_charge_each_descriptor_but_count_overlap(self):
        target = {"intervals": [[0, 1, 256, 200], [1, 257, 256, 200]]}
        result = projected(target, [40, 50, 60], {"0": 1, "1": 257}, 64)
        self.assertEqual((result["references"], result["touches"], result["unique"]), (2, 4, 3))
        self.assertEqual((result["donor_bytes"], result["distinct_donor_bytes"], result["repeated_bytes"]),
                         (200, 150, 50))
        self.assertEqual(result["overlap"], {"1": 2, "2": 1})
        with self.assertRaises(ValueError):
            projected(target, [40, 50, 60], {"0": 1, "1": 256}, 64)


if __name__ == "__main__":
    unittest.main()
