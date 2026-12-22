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

    def test_archives_and_projected_controls(self):
        from collections import Counter
        from pathlib import Path
        import axis_panel
        root=Path(__file__).resolve().parent/"evidence"
        counts=Counter()
        comparison=Counter()
        summaries={}
        for k,tags in ((30,("rounded",)),(73,("rankgap",)),
                       (128,("witness","real","skew","wide")),
                       (129,("boundary","interleave")),(249,("challenge",)),
                       (256,("ranks","excess","real","skew","wide"))):
            for tag in tags:
                def path(mode):
                    return root/f"inline-{tag}-{k}-{mode}-v49.jsonl.gz"

                for key,mode in {"z":"MinBytes",**inline.MODES}.items():
                    header=next(axis_panel.records(path(key)))
                    self.assertEqual((header["revision"],header["binary"]),
                                     ("e1f453e32bc6eca9b8fbc3436a0ee935ee96f0d2",
                                      "11b7701860eeeeed5bfa373ec2e13619e3cd83aeb0e9627f084592338794a191"))
                    self.assertEqual(header["compression"],mode)
                    counts["ledgers"]+=1
                    for rec in axis_panel.replay(path(key)):
                        counts["archives"]+=1
                        name=(rec["case"],k,key,rec["layout"])
                        self.assertNotIn(name,summaries)
                        summaries[name]=rec
                for old,new in (("z","l"),("z","e"),("z","b"),("l","b"),("e","b")):
                    paired=inline.compare(axis_panel.records(path(old)),axis_panel.records(path(new)))
                    counts[old+new]+=sum(section["build"]["attempts"] for section in paired.values())
                    for arm,section in paired.items():
                        self.assertEqual(section["scan"]["requests"],section["scan_physical"]["requests"])
                        self.assertEqual(section["peek"]["requests"],section["peek_physical"]["requests"])
                        self.assertFalse(section["scan_physical"]["more_file_read_bytes"])
                        self.assertFalse(section["scan_physical"]["more_file_seeks"])
                        if (old,new,arm)==("z","b","occurstrict"):
                            comparison.update(section["peek_physical"])
                        if arm=="occurrences":
                            self.assertFalse(section["peek_physical"]["more_bytes"])
                            self.assertFalse(section["peek_physical"]["more_seeks"])
                if tag not in ("rankgap","ranks"):
                    old=root/f"minimum-{tag}-{k}-z-v48.jsonl.gz"
                    def archives(source):
                        for row in axis_panel.records(source):
                            if row.get("task")=="build":
                                yield row["case"],row["layout"],row["image_sha256"]
                    for x,y in zip(archives(old),archives(path("z")),strict=True):
                        self.assertEqual(x,y)
                        counts["old"]+=1
        self.assertEqual(counts,Counter(ledgers=56,archives=297,zl=54,ze=54,zb=135,
                                        lb=54,eb=54,old=100))
        self.assertEqual((comparison["requests"],comparison["less_bytes"],comparison["more_bytes"],
                          comparison["rejected_losses"],comparison["extra_bytes"]),
                         (3240,2297,337,337,431327))
        for case,k,gain in (("rankgroups",256,24),("rankmirror",256,24),
                            ("rankdense",256,0),("rankgap",73,6),("rankpatch",73,3)):
            a,b=[summaries[case,k,key,"occurrences"] for key in ("l","b")]
            self.assertEqual(a["bytes"]-b["bytes"],gain*128)
            self.assertEqual(b["inline_carriers"],128 if gain else 0)
            self.assertEqual(b["inline_unlinked"],128 if k==73 else 0)
