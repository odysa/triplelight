"""Check exact storage floors independently by full equality counts."""
from itertools import pairwise, product
import unittest

import axis_check
import coalesced_check as words
import floor_check
import joint_check
import position_check
import route_check
from test_coalesced import profile


def hard_case(slack):
    leaves=slack+1
    tail=(-3*slack-5)%32
    k=249-3*leaves-4-tail
    rows=[(3,)]*k
    for j in range(leaves+1):
        x=3-j%2
        rows.extend(((x,),(j%2,x)))
    rows.append((x,))
    rows.extend((j%2,) for j in range(tail))
    return rows,len(rows)-1-tail,k


def endpoint_bound(groups):
    """Independent exact attainability table. There is one terminal
    label per choice of the last item. Keep the full vector."""
    previous={}
    for row in groups:
        current={}
        for end in row:
            maximum=0
            for first in row:
                if len(row)>1 and first==end:
                    continue
                for old,e in previous.items():
                    maximum=max(maximum,e+(first==old))
            current[end]=maximum
        previous=current
        yield current


def least_gap(d,w):
    span=max(d-1,1<<(w-1))
    return (span+1-d).bit_length()


class ExactFloor(unittest.TestCase):
    def test_least_gap_crosses_the_next_width_boundary(self):
        self.assertEqual(least_gap(128,8),1)
        for d in range(2,257):
            table={}
            for span in range(d-1,256):
                width=span.bit_length()
                table[width]=min(table.get(width,64),(span+1-d).bit_length())
            for width,gap in table.items():
                self.assertEqual(least_gap(d,width),gap)

    def test_last_label_frontier(self):
        cases=[tuple(i for i in range(3) if x>>i&1) for x in range(1,8)]
        for groups in product(cases,repeat=4):
            for row,opt in zip(groups,endpoint_bound(groups),strict=True):
                best=max(opt.values())
                self.assertLessEqual(sum(v<best for v in opt.values()),1)
                self.assertGreaterEqual(min(opt.values()),best-1)
                self.assertEqual(set(opt),set(row))
            self.assertEqual(floor_check.maximum(groups),max(opt.values()))

    def test_every_residual_can_need_one_more_prefix_state(self):
        for slack in range(32):
            rows,cut,t=hard_case(slack)
            table=words.all_counts(rows,(1,0,0,0))
            best=max(e for e,_ in table)
            size=31+words.words(249-best,2)
            self.assertEqual(sum(map(len,rows)),249)
            self.assertEqual(best,t+slack+2)
            self.assertLess(size,64)
            self.assertEqual(best-(249-4*(size-31)),slack)
            entry=min(trial for (e,_),trial in table.items() if e>=best-slack)
            self.assertEqual(entry[:2],(4,4))
            order=list(reversed(entry[2]))
            edges=[row if u==0 else row[::-1] for row,(_,u) in zip(rows,order,strict=True)]
            seen=sum(a[-1]==b[0] for a,b in pairwise(edges[:cut]))
            self.assertEqual(best-seen,slack+1)

            self.assertEqual(rows,list(route_check.edge_case(slack)))
            for period in range(1,slack+1):
                lower=best-slack
                self.assertEqual(lower%period,(lower+period)%period)
                self.assertGreater(table[lower+period,0][:2],entry[:2])
            for mode,h in (("MinBytes",4),("MaxRepeats",4+3*slack)):
                best_cost,orders,form,states=floor_check.solve(rows,(1,0,0,0),2,0,mode)
                self.assertTrue(form)
                self.assertEqual(best_cost,(h,h))
                self.assertEqual(profile(rows,orders)[0],h)
                self.assertEqual(states,1 if mode=="MaxRepeats" else slack+1)

    def test_owner_replacement_unlocks_masked_displacements(self):
        name="rebid"
        edges=[route_check.selected_pair(name,i,v)
               for i,(v,) in enumerate(route_check.PATTERNS[name])]
        choices=[]
        for mode in ("KeepOwner","MinBytes"):
            (price,carrier),_,_=floor_check.Bids(mode)(edges,ordinary=96)
            choices.append((price-26,carrier))
        self.assertEqual(choices,[(408,0),(392,1)])

    def test_a_one_byte_local_gain_can_disqualify_two_owners(self):
        for name,fee,credits,net in [
            ("boundary",0,[(177,160),(184,159)],[(562,361),(566,360)]),
            ("admission",64,[(336,304),(344,303)],[(992,680),(994,679)]),
        ]:
            edges=[route_check.selected_pair(name,i,v)
                   for i,(v,) in enumerate(route_check.PATTERNS[name])]
            for mode,claim,(total,charge) in zip(("Literal","MinBytes"),credits,net,strict=True):
                stats=[]
                for block in range(2):
                    strip=[(s+2048*block,13,o) for s,o in edges]
                    price,carrier,fields,_=joint_check.offers(
                        strip,position_check.costs,floor_check.Bids(mode))
                    self.assertEqual(carrier,int(mode=="MinBytes"))
                    self.assertEqual(price,charge+26)
                    self.assertEqual(tuple(fields[j][-1] for j in (0,2)),claim)
                    stats.append(fields)
                self.assertEqual(total,2*charge-axis_check.savings(stats,64,fee))

    def test_projection_credit_bound_and_realization(self):
        # A possible excess must first beat the bound obtained by
        # dropping the original width term. It decreases with literals.
        large=[]
        for n in range(2,257):
            step=(n+7)//8
            marks=(n+6)//8
            for d in range(2,n+1):
                b=(d-1).bit_length()
                for c in range(d,n+1):
                    def body(w):
                        return min(words.words(n,w),marks+words.words(c,w))
                    projected=body(b)
                    if step*b-projected<=120:
                        break
                    for w in range(b,65):
                        gap=least_gap(d,w)
                        upper=min(step*b,body(w)-words.words(d,gap))-projected
                        if upper>120:
                            large.append((upper,n,d,c,w,gap))
        self.assertEqual(large,[(121,249,33,53,63,62)])
        name="windfall"
        edges=[route_check.selected_pair(name,i,v)
               for i,(v,) in enumerate(route_check.PATTERNS[name])]
        strip=[(s,13,o) for s,o in edges]
        price,carrier,fields,plans=joint_check.offers(
            strip,position_check.costs,floor_check.Bids("MinBytes"))
        self.assertEqual((price-26,carrier),(448,None))
        self.assertEqual(fields[2],(0,1<<62,33,377))
        self.assertEqual(plans[2][2],1)
        self.assertEqual(len(axis_check.words(plans[2][0]))-13,256)
        self.assertEqual(axis_check.savings([fields],64,64),122)

    def test_local_gap_width_can_overstate_page_credit_by_256(self):
        name="excess"
        edges=[route_check.selected_pair(name,i,v)
               for i,(v,) in enumerate(route_check.PATTERNS[name])]
        strip=[(s,13,o) for s,o in edges]
        price,carrier,fields,plans=joint_check.offers(
            strip,position_check.costs,floor_check.Bids("MinBytes"))
        self.assertEqual((price-26,carrier),(2048,1))
        self.assertEqual(fields[2],(0,(1<<63)+255,256,1792))
        self.assertEqual(plans[2][2],None)
        self.assertEqual(len(axis_check.words(plans[2][0]))-13,2048)
        self.assertEqual(axis_check.cost(256,1<<63),1836)
        self.assertEqual(axis_check.savings([fields],64),0)

    def test_controls_share_sources_and_meet_their_own_page_budget(self):
        from collections import Counter
        from pathlib import Path
        import axis_panel

        root=Path(__file__).resolve().parent/"evidence"
        results={}
        counts=Counter()
        for k,tags in ((30,("rounded",)),(128,("witness","real","skew","wide")),
                       (129,("boundary","interleave")),(249,("challenge",)),
                       (256,("excess","real","skew","wide"))):
            for tag in tags:
                def path(mode):
                    return root/f"minimum-{tag}-{k}-{mode}-v48.jsonl.gz"

                for key,policy in floor_check.MODES.items():
                    header=next(axis_panel.records(path(key)))
                    self.assertEqual((header["revision"],header["binary"]),
                                     ("f0a418638ccd1f90aefd5aa827a71a7e1adc9946",
                                      "e828af06e8e4840881e55e60e13fc68cd9ad05fe85f342e0e1a188d822f8045e"))
                    self.assertEqual(header["compression"],policy)
                    counts["ledgers"]+=1
                    for record in axis_panel.replay(path(key)):
                        counts["archives"]+=1
                        name=record["case"],k,record["layout"],key
                        self.assertNotIn(name,results)
                        results[name]=record
                for a,b in (("o","y"),("o","z"),("y","z"),("x","z")):
                    pair=floor_check.compare(axis_panel.records(path(a)),axis_panel.records(path(b)))
                    counts[a+b]+=sum(data["build"]["attempts"] for data in pair.values())
                    for summary in pair.values():
                        self.assertEqual(summary["scan"]["requests"],summary["scan_physical"]["requests"])
                        self.assertEqual(summary["peek"]["requests"],summary["peek_physical"]["requests"])
        self.assertEqual(counts,Counter(ledgers=48,archives=340,oy=40,oz=100,yz=40,xz=100))
        for case,k,arm,expected in (
            ("boundary",129,"occurrences",(1004,1002)),
            ("boundary",129,"occurlate",(844,844)),
            ("boundary",129,"occurstrict",(844,848)),
            ("admission",249,"occurpriced",(1274,1276)),
            ("windfall",249,"occurpriced",(1178,934)),
            ("interleave",129,"occurstrict",(90260,90260)),
        ):
            self.assertEqual(tuple(results[case,k,arm,key]["bytes"] for key in ("o","z")),expected)
        x,z=[results["slack",249,"occurrences",key] for key in ("x","z")]
        self.assertEqual((x["run_states"],z["run_states"]),(1,32))
        self.assertEqual((x["priced_after"],z["priced_after"]),(6464,512))
        self.assertEqual(x["bytes"],z["bytes"])
