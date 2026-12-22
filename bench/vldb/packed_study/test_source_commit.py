"""Independent finite check of whole-owner reconstruction after clipping."""
from bisect import bisect_left
from itertools import chain
import unittest


def families(block):
    # Every nonempty increasing subset. The prefix can start in a mixed
    # frame, and clipping bounds may lie in gaps between consecutive IDs.
    for subset in range(1, 1 << 9):
        ids = tuple(i for i in range(9) if subset >> i & 1)
        for pad in range(block):
            frames = [[] for _ in range((len(ids)+pad+block-1)//block)]
            for rank, value in enumerate(ids, pad):
                frames[rank//block].append(value)
            fences = [f[-1] for f in frames]
            for low in range(ids[0], ids[-1]+1):
                for high in range(low, ids[-1]+1):
                    left, right = bisect_left(fences, low), bisect_left(fences, high)
                    scanned = tuple(chain.from_iterable(frames[left:right+1]))
                    yield ids, scanned, low, high


class DeferredOwnership(unittest.TestCase):
    def test_all_mixed_seams(self):
        for block in range(1, 5):
            maximum = calls = 0
            for ids, scanned, low, high in families(block):
                calls += 1
                whole = sum(1 << i for i in scanned)
                closed = ((1 << (high+1)) - 1) ^ ((1 << low) - 1)
                retained = whole & closed
                visible = [i for i in ids if low <= i <= high]
                self.assertEqual(retained, sum(1 << i for i in visible))
                discarded = whole & ~retained
                maximum = max(maximum, discarded.bit_count())
                self.assertEqual(len(scanned), len(visible) + discarded.bit_count())
                self.assertEqual(whole, retained | discarded)
            self.assertEqual(maximum, 2*block-1)
            # Independently count the 9 singleton subsets plus all pairs
            # of extremes and arbitrary choices of the interior values.
            count = 9 + sum((9-k) * (1 << (k-1)) * (k+1)*(k+2)//2 for k in range(1, 9))
            self.assertEqual(calls, block*count)
