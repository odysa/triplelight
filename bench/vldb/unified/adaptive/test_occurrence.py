"""Check both physical carrier choices, inferred charges and negative cases."""
from collections import Counter
import struct
import unittest

import occurrence_check as occurrence


class Occurrences(unittest.TestCase):
    def test_word_boundaries(self):
        for width in range(1,65):
            limit=(1<<width)-1
            base=(1<<64)-1-limit
            values=[base,base+limit,base+limit//3,base,base+limit//2]*19
            buf=occurrence.column(values)
            self.assertEqual(struct.unpack_from("<QIB",buf),(base,len(values),128+width))
            codes=int.from_bytes(buf[13:],"little")
            for value in values:
                self.assertEqual((codes&limit)+base,value)
                codes>>=width
            self.assertEqual(codes,0)

    def test_occurrence_owns_either_coordinate(self):
        n=128
        for side in [0,1]:
            edges=[(i*65537,(i*17)%19)[::1-2*side] for i in range(n)]
            (cost,target),fields,labels=occurrence.choice(edges,80)
            self.assertEqual(side,target)
            rows=sorted(edges,key=lambda e:e[1-side])
            fields[side]=occurrence.column([e[side] for e in rows])
            expected=b"".join(fields)+occurrence.matrix(edges,labels,side)
            self.assertEqual(len(expected),cost+1)
            counts,usage=Counter(),Counter()
            self.assertEqual(occurrence.inspect(expected,edges,80,counts,usage),cost+1)
            occurrence.accumulate(counts,usage)
            self.assertEqual(counts["generated_slots"],128)
            self.assertEqual(counts["representatives"],128)
            self.assertEqual(counts["rank_planes"],112)
            self.assertEqual(counts["peak_rank_bytes"],496)
            for at in [0,11,13,len(expected)-1]:
                altered=bytearray(expected)
                altered[at]^=2
                with self.assertRaises(ValueError):
                    occurrence.inspect(altered,edges,80,Counter(),Counter())

    def test_zero_width_and_existing_exact_shapes(self):
        for edges in [[(i,i) for i in range(128)],
                      [(i,7) for i in range(128)],
                      [(7,i) for i in range(128)]]:
            self.assertIsNone(occurrence.inspect(b"",edges,0,Counter(),Counter()))

    def test_charges_do_not_hide_repeated_rank_derivation(self):
        base=dict(bytes=2200,seeks=3,sorted=5,buffered=42)
        direct=dict(bytes=1900,seeks=3,sorted=133,buffered=552,generated_parts=2,
                    generated_slots=128,representatives=126,rank_planes=96,rank_reads=2000,
                    peak_rank_bytes=350)
        occurrence.verify(direct)
        occurrence.compare(direct,base)
        for field in ("sorted","buffered","seeks"):
            with self.assertRaises(ValueError):
                occurrence.compare({**direct,field:direct[field]+1},base)
        with self.assertRaises(ValueError):
            occurrence.verify({**direct,"rank_reads":127})


if __name__=="__main__":
    unittest.main()
