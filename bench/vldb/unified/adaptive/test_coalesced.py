"""Independent enumeration including noncanonical physical lists."""
from itertools import permutations, product
import unittest

import coalesced_check as exact
import prefix_check


def profile(groups,orders):
    physical=[]
    start=0
    for row,sequence in zip(groups,orders,strict=True):
        physical.append([(start+i,start+i,row[i]) for i in sequence])
        start+=len(row)
    return prefix_check.metrics(physical)


class WholeWords(unittest.TestCase):
    def test_all_permutations_and_forms(self):
        subsets=[tuple(x for x in range(3) if mask>>x&1) for mask in range(1,8)]
        checked=0
        for groups in product(subsets,repeat=3):
            n=sum(map(len,groups))
            options=[tuple(permutations(range(len(g)))) for g in groups]
            all_scores=[profile(groups,orders) for orders in product(*options)]
            for width,prices,fee in (
                    (1,(1,1,1,5),1),(13,(3,7,2,8),1),(33,(1,0,0,0),2),
                    (48,(0,0,0,0),1),(63,(1,1,1,4),0),(64,(65535,)*4,65535)):
                def score(values,linked):
                    size=exact.words(values[3],width)+(n+6)//8 if linked else exact.words(n,width)
                    return prefix_check.objective(prices,values)+fee*size,values[0],linked
                optimum=min(score(values,b) for values in all_scores for b in (True,False))
                best,orders,linked,states=exact.solve(groups,prices,width,fee,"Joint")
                self.assertEqual(optimum,score(profile(groups,orders),linked))
                self.assertEqual(optimum,(*best,linked))
                self.assertLessEqual(states,64)
                checked+=1
        self.assertEqual(checked,2058)

    def test_rounding_excludes_every_linear_price(self):
        import route_check
        groups=route_check.PATTERNS["rounded"]
        prices=1,0,0,0
        frontier=exact.all_counts(groups,prices)
        self.assertEqual({e:h for (e,_),(_,h,_) in frontier.items()},{0:1,1:4,2:5})
        for mode,cost,h,linked in [("AfterPlacement",57,1,False),("Joint",56,4,True),
                                     ("Unpacked",60,4,False)]:
            best,orders,form,_=exact.solve(groups,prices,13,1,mode)
            self.assertEqual((best,form),((cost,h),linked))
            self.assertEqual(profile(groups,orders)[0],h)

    def test_all_residues_and_word_budgets(self):
        for w in range(1,65):
            groups=[(1,),(0,1)]*85+[(1,)]
            q=exact.preflight(groups,w)
            self.assertLessEqual(q,64)
            if w>=3:
                self.assertEqual(q,64//exact.gcd(w,64))
            self.assertEqual(exact.preflight([(i,) for i in range(256)],w),0)

    def test_mask_padding_and_both_marker_bits(self):
        import occurrence_check
        import struct
        ids=[0,0,7,7,7,1,1,2,0,0,0]
        raw=occurrence_check.column(ids,expanded=True,linked=True)
        self.assertEqual(struct.unpack_from("<QIB",raw),(0,0xc000000b,131))
        self.assertEqual(raw[13:15],bytes((0x2d,3)))
        self.assertEqual(int.from_bytes(raw[15:],"little"),7*8+64+2*512)

    def test_matched_archive_controls(self):
        import axis_panel
        from collections import Counter
        from pathlib import Path

        root=Path(__file__).resolve().parent/"evidence"
        totals=Counter()
        pairs=Counter()
        for k in (30,128,256):
            tags={30:("rounded",),128:("witness","real","skew","wide"),256:("real","skew","wide")}[k]
            modes=("r0","p1","u1","r1") if k==30 else ("r0","r1","p4","u4","r4")
            for tag in tags:
                def ledger(mode):
                    return root/f"coalesced-{tag}-{k}-{mode}-v47.jsonl.gz"

                def hashes(path):
                    return {
                            (e["case"],e["layout"]):e["image_sha256"]
                            for e in axis_panel.records(path) if e.get("task")=="build"}

                if k!=30:
                    old=hashes(root/f"prefix-{tag}-{k}-0000-v46.jsonl.gz")
                    for key,value in hashes(ledger("r0")).items():
                        if key in old:
                            self.assertEqual(value,old[key])
                            totals["matching"]+=1
                prices={}
                for mode in modes:
                    path=ledger(mode)
                    head=next(axis_panel.records(path))
                    self.assertEqual(head["revision"],"86c612c39e6b6bcdd8b0f218dc8e1763359381ab")
                    self.assertEqual(head["run_mode"],exact.MODES[mode[0]])
                    self.assertEqual(head["run_fee"],int(mode[1:]))
                    self.assertEqual(head["prefix_prices"],[1,0,0,0] if k==30 else [1]*4)
                    totals["ledgers"]+=1
                    for record in axis_panel.replay(path):
                        totals["builds"]+=1
                        if mode.startswith("r"):
                            fee=record["run_fee"]
                            size=record["run_body"]
                            work=record["priced_after"]-fee*size
                            key=record["case"],record["layout"]
                            if key in prices:
                                old,prior,amount=prices[key]
                                self.assertLessEqual(size,amount)
                                self.assertLessEqual(old*(amount-size),work-prior)
                                self.assertLessEqual(work-prior,fee*(amount-size))
                            prices[key]=fee,work,size
                        if mode=="r0" or mode.startswith("u"):
                            self.assertEqual((record["run_saved"],record["run_linked"]),(0,0))
                        if mode.startswith("r") and int(mode[1:])>0:
                            self.assertLessEqual(record["priced_after"],record["priced_before"])
                        if k==30 and mode=="r1" and record["layout"]=="occurrences":
                            self.assertEqual(record["run_saved"],4*record["run_copies"])
                            self.assertGreater(record["run_linked"],0)
                    if mode not in ("r1","r4"):
                        continue
                    bases=["r0"]
                    if k==30 or mode=="r4":
                        bases.extend(("p"+mode[1:],"u"+mode[1:]))
                    for base in bases:
                        result=exact.compare(axis_panel.records(ledger(base)),axis_panel.records(path))
                        bill=result["build"]
                        pairs[base[0]]+=bill["attempts"]
                        totals["saved_"+base[0]]+=bill["saved"]
                        self.assertLessEqual(bill["cost_after"],bill["cost_before"])
                        for task,width in (("scan",6),("peek",120)):
                            for suffix in ("","_physical"):
                                self.assertEqual(result[task+suffix]["requests"],width*bill["attempts"])
        self.assertEqual((totals["ledgers"],totals["builds"],totals["matching"]),(39,128,20))
        self.assertEqual(pairs,Counter(r=50,p=26,u=26))
        for arm in ("r","p","u"):
            self.assertGreater(totals["saved_"+arm],0)
