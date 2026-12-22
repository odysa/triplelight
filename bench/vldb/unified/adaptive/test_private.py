"""Finite checks for the inline support substitution and its limits."""
from io import BytesIO
from itertools import combinations,product
from random import Random
import struct
import unittest

import axis_check
import private_check as inline
import position_check


def size(d,gap):
    if not gap:
        return 0
    q=d-1
    low=min(62,max(1,gap//q).bit_length()-1)
    return (max(0,q*(1+low)+(gap>>low)-13)+7)//8


def group(domains):
    width=len(domains)
    base=min(ids[0] for ids in domains)
    count=sum(map(len,domains))
    last=max((ids[-1]-base)*width+i for i,ids in enumerate(domains))
    gap=last+1-count
    charge=axis_check.cost(count,gap)
    local=bound=excess=0
    low=max(1,gap//count).bit_length()-1
    for ids in domains:
        d=len(ids)
        g=ids[-1]-ids[0]+1-d
        excess+=g
        local+=size(d,g)
        bound+=min(7,d*(1+low)+(g>>low))
    return excess<=gap and charge-local>=12+(bound+7)//8>=12+(width+7)//8


def first(name):
    out=BytesIO()
    inline.fixture(out,name)
    edges=[(s,o) for s,p,o in struct.iter_unpack("<3Q",out.getvalue()) if p==13]
    labels=[{v:i for i,v in enumerate(sorted(set(ids)))} for ids in zip(*edges)]
    dims=tuple(map(len,labels))
    pairs=sorted((labels[0][s],labels[1][o]) for s,o in edges)
    ordinary=position_check.costs(pairs,dims,position_check.DIRECT)
    return edges,ordinary


class LocalAlphabet(unittest.TestCase):
    def test_terminal_marker_and_prefix_nibble(self):
        self.assertEqual(inline.alphabet([0,2,4]),struct.pack("<QIB",0,2+(2<<8)+(2<<20),65))
        self.assertEqual(len(inline.alphabet([0,2**64-1])),20)
        for n in range(2,257):
            for top in (n,2**32-1,2**64-1):
                ids=[i*top//(n-1) for i in range(n)]
                self.assertEqual(len(inline.alphabet(ids))-13,size(n,top+1-n))

    def test_width_choice_and_sorted_word_replacement(self):
        minimum=100
        for d in range(2,257):
            q=d-1
            for w in range(1,65):
                # Extreme gaps for this width and neighbors of a fold.
                folds=max(0,w-q.bit_length())
                for gap in {1<<(w-1),(1<<w)-1,(q<<folds)-1,q<<folds,(q<<folds)+1}:
                    if gap<=0 or gap+q>=1<<64:
                        continue
                    low=min(62,max(1,gap//q).bit_length()-1)
                    def cost(b):
                        return q*(1+b)+(gap>>b)
                    self.assertEqual(cost(low),min(map(cost,range(63))))
                    width=gap.bit_length()
                    raw=8*((d*width+63)//64)
                    saved=raw-size(d,gap)
                    minimum=min(minimum,saved)
                    self.assertGreaterEqual(saved,min(raw,(width+12-int(width==64))//8))
        self.assertEqual(minimum,1)

    def test_all_owner_subsets_and_wide_groups(self):
        choices=[v for n in range(1,5) for v in combinations(range(4),n)]
        for g in range(1,5):
            self.assertTrue(all(map(group,product(choices,repeat=g))))
        rng=Random(99)
        for g in range(1,65):
            rows=[]
            for n in range(g):
                d=1+rng.randrange(256)
                ids={rng.getrandbits(64) for _ in range(d)}
                if n%3==0:
                    ids.add(0)
                if n%5==0:
                    ids.add(2**64-1)
                rows.append(sorted(ids)[:256])
            self.assertTrue(group(rows))

    def test_ordinal_unlinked_advantage_has_a_sharp_six_byte_limit(self):
        gains=[]
        for b in range(1,9):
            values=[]
            for n in range((1<<(b-1))+1,257):
                delta=b*((n+7)//8)-8*((n*b+63)//64)
                if not n%8:
                    self.assertLessEqual(delta,0)
                values.append(delta)
            gains.append(max(values))
        self.assertEqual(gains,[0,0,2,0,4,4,6,0])
        self.assertEqual(7*((73+7)//8)-8*((73*7+63)//64),6)

    def test_paired_witnesses_exercise_both_directions(self):
        for name in inline.PATTERNS:
            edges,ordinary=first(name)
            price=inline.Bids("PrivateBoth")
            (_,carrier),_,_=price(edges,ordinary)
            if name in ("rankdense","densemix"):
                self.assertFalse(any(price.keys))
                continue
            self.assertTrue(price.ordinal)
            self.assertEqual(carrier,int(name!="rankmirror"))
            if name in ("rankpatch","rankgap"):
                old=inline.Bids("PrivateLabels")
                (prior,_),_,_=old(edges,ordinary)
                (after,_),_,_=price(edges,ordinary)
                self.assertEqual(prior-after,6 if name=='rankgap' else 3)


    def test_window_fallback_separates_mixed_and_pure_controls(self):
        import page_check
        from collections import Counter
        for name in inline.PATTERNS:
            out=BytesIO()
            inline.fixture(out,name)
            n=out.tell()//24
            out.seek(0)
            frames=page_check.adaptive(out,n,n//128,"auto",Counter())
            widths=[len({p for _,p,_ in strip}) for strip in frames]
            self.assertEqual(len(widths),128)
            self.assertEqual(set(widths),{8 if name in ('rankmix','densemix') else 1})
