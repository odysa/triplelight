"""Exhaustive small codebooks and preserved failed comparisons."""
import unittest

from terminal_check import OUT, audit, book, geometry, price, vector, width


class Terminal(unittest.TestCase):
    def test_block_encoding_all_offsets(self):
        for sigma in range(3,152):
            if geometry(sigma) is None:
                continue
            c,r=geometry(sigma)
            k=1<<(width(sigma)-1)
            hist=[(19*i+73)%89 for i in range(c+r)]
            exact=[]
            for t in range(c-r+1):
                words=book(c,r,t)
                self.assertEqual(len(words),c+r)
                self.assertEqual(sum(item[1] for item in words),r)
                self.assertEqual(words,sorted(set(words)))
                self.assertTrue(all(q<c and (not d or chosen) for q,d,chosen in words))
                self.assertGreaterEqual((k//c)*len(words),sigma)
                # Materialize unit edges, order by reversed prefix residue.
                edges=sorted((f"{q:0{width(c)}b}"[::-1],pair)
                    for i,(q,_,pair) in enumerate(words) for _ in range(hist[i]))
                live=[i for i,(_,pair) in enumerate(edges) if pair]
                self.assertEqual(live,list(range(live[0],live[-1]+1)))
                exact.append((len(live),t))
            got=price(hist,sum(hist),sigma,1 << 62,"price")
            self.assertEqual((got["active"],got["first"]),min(exact))

    def test_conditional_envelope_uses_weighted_labels(self):
        sigma=305_877_616
        c,r=geometry(sigma)
        self.assertEqual((c,r),(64,9))
        uses=[sum(book(c,r,t)[i][2] for t in range(c-r+1)) for i in range(c+r)]
        self.assertEqual(max(uses),18)
        n=1_253_567_798
        bound=n*max(uses)//(c-r+1)
        self.assertEqual(vector(n)-vector(bound)-16,119_620_568)

    def test_direct_reads_can_improve_while_windowed_reads_regress(self):
        images,tables,_=audit("ontology",OUT)
        self.assertLess(images["price"]["length"],images["off"]["length"])
        for window,better in (("off",True),("refund",False)):
            key="pso",None,71_496,"seeded",window
            before=tables["off"][key]["read_bytes"]
            after=tables["price"][key]["read_bytes"]
            self.assertEqual(after<before,better)


if __name__=="__main__":
    unittest.main()
