"""The full native–reverse frontier over arbitrary peer permutations."""
from itertools import permutations, product
from random import Random
from unittest import TestCase

from test_routes import physical
import route_check
import turn_check as turn


def brute(groups):
    exact={}
    for arrangement in product(*(permutations(part) for part in groups)):
        q,h=turn.cost(arrangement)
        exact[q]=min(exact.get(q,h),h)
    return sorted(((q,v) for q,v in exact.items()
                   if all(v<w for p,w in exact.items() if p<q)),reverse=True)


class Turned(TestCase):
    def test_every_nondominated_bidirectional_tradeoff(self):
        alphabet=[tuple(x for x in range(3) if mask&(1<<x)) for mask in range(1,8)]
        total=0
        for m in range(1,5):
            for values in product(alphabet,repeat=m):
                groups=physical(values)
                curve=turn.Curve(values)
                self.assertEqual(curve.scores(),brute(groups))
                for a,expected in enumerate(curve.scores()):
                    self.assertEqual(turn.cost(turn.rotate(groups,curve.cuts(a))),expected)
                self.assertEqual(curve.cuts(len(curve.marginal)),
                                 route_check.optimum(values,curve.arcs))
                self.assertEqual(curve.select(3),0)
                total+=1
        self.assertEqual(total,2800)

    def test_discrete_allocation_against_all_joint_schedules(self):
        rng=Random(222101)
        tested=0
        for _ in range(400):
            curves=[turn.Curve([sorted(rng.sample(range(16),rng.randint(1,5)))
                    for _ in range(rng.randint(1,10))]) for _ in range(3)]
            costs=[(sum(c.penalties[a] for c,a in zip(curves,allocation,strict=True)),sum(allocation))
                   for allocation in product(*(range(len(c.paths)) for c in curves))]
            for budget in range(max(x[0] for x in costs)+1):
                selected,left=turn.allocate(curves,budget)
                self.assertEqual(max((v,-p) for p,v in costs if p<=budget),(sum(selected),left-budget))
                tested+=1
        self.assertGreater(tested,400)

    def test_every_possible_isolated_chain_price(self):
        for m in range(1,128):
            rows=[[m]]+[[i-1,i] for i in reversed(range(1,m+1))]+[[0]]
            curve=turn.Curve(rows)
            self.assertEqual(curve.marginal,[2*m+1])
            self.assertEqual(curve.select(2*m+1),0)
            self.assertEqual(curve.select(2*m+2),1)

    def test_price_can_evict_an_earlier_physical_choice(self):
        rows=route_check.PATTERNS["exchange"]
        curve=turn.Curve(rows)
        self.assertEqual(curve.marginal,[3,7])
        self.assertEqual(curve.paths[1][1],(2,))
        self.assertEqual(curve.paths[2][1],(0,3))
        self.assertEqual([curve.select(w) for w in (0,3,4,6,7,8,256)],[0,0,1,1,1,2,2])
        self.assertEqual(turn.Curve(route_check.PATTERNS["linked"]).marginal,[127])

    def test_native_extent_is_at_most_three_times_reverse_minus_two(self):
        # Every neighboring pair of chains shares an endpoint.
        for count in range(1,86):
            rows=[[count]]
            for i in reversed(range(1,count+1)):
                rows.extend(([i-1,i],[i-1]))
            curve=turn.Curve(rows)
            reverse,native=curve.scores()[-1]
            self.assertEqual((reverse,native),(count+1,3*count+1))
            self.assertEqual(native,3*reverse-2)
            self.assertEqual(curve.marginal,[3]*count)

    def test_retained_prices_and_unchanged_archives(self):
        from collections import Counter,defaultdict
        from pathlib import Path
        import axis_panel

        def builds(path):
            return [(r["case"],r["layout"],r["image_sha256"]) for r in axis_panel.records(path)
                    if r.get("task")=="build"]

        root=Path(__file__).resolve().parent/"evidence"
        panels=archives=identical=0
        totals=defaultdict(Counter)
        for k in (128,256):
            prices=(0,4,6,8,256) if k==128 else (0,256)
            for tag in ("real","skew","wide","splits"):
                if k==256 and tag=="splits":
                    continue
                zero=root/f"turned-{tag}-{k}-0-v45.jsonl.gz"
                prior=root/f"forward-{tag}-{k}-v44.jsonl.gz"
                old={(name,arm):sha for name,arm,sha in builds(prior)}
                for name,arm,sha in builds(zero):
                    if name not in ("exchange","linked"):
                        self.assertEqual(sha,old[name,arm])
                        identical+=1
                last={}
                for price in prices:
                    path=root/f"turned-{tag}-{k}-{price}-v45.jsonl.gz"
                    first=next(axis_panel.records(path))
                    self.assertEqual(first["revision"],"23edf4f0c71dda20e6c5f24c562d64484047009d")
                    self.assertEqual(first["turn_price"],price)
                    panels+=1
                    for record in axis_panel.replay(path):
                        key=record["case"],record["layout"]
                        prev=last.get(key,(0,0))
                        pair=record["turn_saved"],record["turn_extra"]
                        self.assertTrue(all(x<=y for x,y in zip(prev,pair,strict=True)))
                        if price==256:
                            self.assertEqual(pair[0],sum(record["marginal"].values()))
                        last[key]=pair
                        archives+=1
                    if price:
                        counts=turn.compare(axis_panel.records(zero),axis_panel.records(path))
                        for task,bill in counts.items():
                            totals[task].update(bill)
        self.assertEqual((panels,archives,identical),(26,212,44))
        self.assertEqual(totals["build"]["attempts"],160)
        for task,requests in (("scan",960),("peek",19_200)):
            self.assertEqual(totals[task]["requests"],requests)
            self.assertEqual(totals[task+"_physical"]["requests"],requests)

    def test_fewer_runs_can_raise_local_reads(self):
        from collections import Counter

        groups=((16,),(12,),(6,),(5,),(4,),(1,27),(25,),(23,),(14,),(8,),(7,))
        edges=[(i,x) for i,g in enumerate(groups) for x in g]
        result=[]
        for value in (0,256):
            part=turn.Physical(13,edges,1,value,Counter())
            bill=Counter()
            part.project(bill,0)
            part.project(bill,2)
            result.append((part.runs,part.native,bill["updates"],bill["comparisons"],
                           bill["packed_reads"]+bill["cache_reads"]))
        self.assertEqual(result,[(11,1,53,25,1014),(10,4,49,28,1026)])

        import hashlib
        import json
        from pathlib import Path
        import struct

        raw=b"".join(struct.pack("<3Q",i,13,x) for i,x in edges)
        path=Path(__file__).resolve().parent/"evidence"/"turn-counterexample-v45.jsonl"
        head,left,right=map(json.loads,path.read_text().splitlines())
        self.assertEqual(head["revision"],"23edf4f0c71dda20e6c5f24c562d64484047009d")
        self.assertEqual(head["rows"],hashlib.sha256(raw).hexdigest())
        self.assertEqual((left["price"],right["price"]),(0,256))
        self.assertNotEqual(left["image"],right["image"])
        self.assertEqual(left["build"]["image_bytes"],right["build"]["image_bytes"])
        for trial,expect in zip((left,right),result,strict=True):
            self.assertEqual(trial["build"]["generated_slots"],12)
            for event,gold in zip(trial["responses"],head["truth"],strict=True):
                self.assertEqual({k:event[k] for k in gold},gold)
            reads=sum(e["walk_packed_reads"]+e["walk_cache_reads"] for e in trial["responses"])
            self.assertEqual(reads,3*expect[-1])
