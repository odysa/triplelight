"""Check exact clipped intervals against arbitrary physical permutations."""
from itertools import permutations, product, pairwise
from random import Random
from unittest import TestCase

import interval_check
import interval_sweep
import prefix_check


def witnesses(xs):
    n=len(xs)
    u,v=xs[0],xs[-1]
    values=tuple(range(n))
    if u==0 and v==n-1:
        return (values,)
    if u>v:
        return (values[u:]+values[v+1:u]+values[:v+1],)
    return tuple(values[u:t+1]+values[v+1:]+values[:u]+values[t+1:v+1]
                 for t in range(u,v) if xs[xs.index(t)+1]!=t+1)


def local(perm,lo,hi):
    h=q=hi-lo+1
    for x,y in zip(perm,perm[1:]):
        if lo<=x<y<=hi:
            q-=1
            h-=x+1==y
    return h,q


def terms(perm,lo,hi):
    u,v=perm[0],perm[-1]
    if u==0 and v==len(perm)-1:
        return 1,1
    if u>v:
        d=sum(lo<=x<hi for x in {u-1,v})
        return 1+d,1+d
    t=next(x for x in range(u,v) if perm[perm.index(x)+1]!=x+1)
    d=sum(lo<=x<hi for x in (u-1,t,v))
    return 1+d,1+(d>0)


def queries(groups,w):
    a,b,c,d=w
    bounds=tuple((0,len(g)) for g in groups)
    yield False,a,bounds
    yield True,b,bounds
    for i,row in enumerate(groups):
        yield False,d[i],tuple((0,len(g)*(i==j)) for j,g in enumerate(groups))
    for k,v in c.items():
        if v:
            yield True,v,tuple((g.index(k),g.index(k)+1) if k in g else (0,0) for g in groups)


def explicit(groups,order,query):
    reverse,_,bounds=query
    address={(i,x):q for q,(i,x) in enumerate((j,x) for j,g in enumerate(order) for x in g)}
    selected=[(i,x) for i,(a,b) in enumerate(bounds) for x in range(a,b)]
    if not reverse:
        return len(selected)-sum(address[p]+1==address[q] for p,q in pairwise(selected))
    path=sorted(selected,key=address.get)
    return len(path)-sum(address[p]+1==address[q] and groups[p[0]][p[1]]<=groups[q[0]][q[1]]
                         for p,q in pairwise(path))


def oracle(groups,order,w):
    xs=[]
    for query in queries(groups,w):
        xs.append((query[1],explicit(groups,order,query)))
    return sum(a*b for a,b in xs),xs[0][1]


def brute(groups,w):
    best=cyclic=None
    for perm in product(*(permutations(range(len(g))) for g in groups)):
        value=oracle(groups,perm,w)
        if best is None or value<best:
            best=value
        if all(all((x+1)%len(g)==y for x,y in pairwise(g)) for g in perm):
            if cyclic is None or value<cyclic:
                cyclic=value
    return best,cyclic


def limit_score(groups,weights,cap):
    """For each peer test all orders with at most cap native pieces.
    Use the resulting physical adjacencies directly, without formulas
    for the optimal positions of any cuts.
    """
    a,b,d,c=weights
    previous={None:0}
    for group in groups:
        current={}
        for order in permutations(range(len(group))):
            pieces=1+sum(x+1!=y for x,y in pairwise(order))
            if pieces>cap:
                continue
            labels=[group[x] for x in order]
            r=1+sum(x>y for x,y in pairwise(labels))
            body=(a+d)*pieces+b*r+c*len(group)
            best=None
            for prior,cost in previous.items():
                value=cost+body
                if prior is not None:
                    old,at_end=prior
                    value-=a*(at_end and order[0]==0)+b*(old<=labels[0])+c*(old==labels[0])
                best=value if best is None else min(best,value)
            key=labels[-1],order[-1]+1==len(order)
            current[key]=min(current.get(key,best),best)
        previous=current
    return min(previous.values())


def sharp_witness(t):
    return ([[t+1]]+[[i,i+1] for i in range(t,0,-1)]+
            [[0,1,t+2,t+3],[t+2]])


class Clipped(TestCase):
    def test_simultaneous_dominance_of_every_interval(self):
        total=clips=pairs=0
        for n in range(1,9):
            for perm in permutations(range(n)):
                total+=1
                options=witnesses(perm)
                self.assertTrue(options)
                for candidate in options:
                    pairs+=1
                    self.assertEqual((candidate[0],candidate[-1]),(perm[0],perm[-1]))
                    self.assertEqual(sorted(candidate),list(range(n)))
                    for hi in range(n):
                        for lo in range(hi+1):
                            clips+=1
                            h,q=local(perm,lo,hi)
                            x,y=local(candidate,lo,hi)
                            if x>h or y>q or terms(candidate,lo,hi)!=(x,y):
                                self.fail((perm,candidate,lo,hi,h,q,x,y))
        self.assertEqual((total,pairs,clips),(46233,76629,2679859))

    def test_all_peer_permutations_against_both_endpoint_solvers(self):
        rng=Random(940267)
        tested=better=0
        alphabet=[tuple(j for j in range(3) if mask&(1<<j)) for mask in range(1,8)]
        for size in range(1,5):
            for groups in product(alphabet,repeat=size):
                a,b,d,c=(rng.randrange(v) for v in (5,9,5,16))
                query=a,b,dict.fromkeys(range(3),c),[d]*size
                unrestricted,restricted=brute(groups,query)
                for flag,best in enumerate((unrestricted,restricted)):
                    score,order=prefix_check.optimize(groups,(a,b,d,c),bool(flag))
                    self.assertEqual(score,best)
                    self.assertEqual(oracle(groups,order,query),best)
                    if b+2*c<=3*a+d:
                        self.assertEqual(score[1],1)
                    if c<=2*a+d:
                        self.assertEqual(score,restricted)
                    if c<=2*(a+d):
                        self.assertFalse(any(0<p[0]<p[-1]<len(p)-1 for p in order))
                score,order=interval_check.optimize(groups,queries(groups,query))
                self.assertEqual(score,unrestricted[0])
                self.assertEqual(oracle(groups,order,query)[0],score)
                better+=unrestricted[0]<restricted[0]
                tested+=1
        self.assertEqual(tested,2800)
        self.assertGreater(better,0)

    def test_sharp_thresholds(self):
        tested=0
        for seq in (([1],[0,1],[0]),([2],[0,1,2],[0]),([1],[0,1,2,3],[2])):
            for a,b,c,d in product(range(4),range(4),range(9),range(4)):
                w=a,b,dict.fromkeys(range(4),c),[d]*3
                exact,cycles=brute(seq,w)
                changed=exact<oracle(seq,[tuple(range(len(g))) for g in seq],w)
                if len(seq[1])==2:
                    self.assertEqual(changed,b+2*c>3*a+d)
                if len(seq[1])==3:
                    self.assertEqual(exact<cycles,c>2*a+d)
                if len(seq[1])==4 and b>=a and c>2*(a+d):
                    self.assertLess(exact,cycles)
                tested+=1
        self.assertEqual(tested,1728)

    def test_arbitrary_intervals_and_nonnegative_weights(self):
        rng=Random(9174)
        for _ in range(900):
            groups=[]
            budget=8
            while budget:
                d=rng.randint(1,min(4,budget))
                groups.append(sorted(rng.sample(range(10),d)))
                budget-=d
            work=[]
            for _ in range(rng.randint(1,13)):
                cuts=[sorted(rng.choices(range(len(g)+1),k=2)) for g in groups]
                work.append((rng.choice([True,False]),rng.randint(0,5),cuts))

            def score(perm):
                return sum(q[1]*explicit(groups,perm,q) for q in work)

            best=min(map(score,product(*(permutations(range(len(g))) for g in groups))))
            value,order=interval_check.optimize(groups,work)
            self.assertEqual(best,value)
            self.assertEqual(value,score(order))
            self.assertEqual(interval_sweep.optimize(groups,work),(value,order))

    def test_long_clips_and_tied_costs(self):
        rng=Random(314159)
        for _ in range(250):
            groups=[]
            for _ in range(rng.randint(1,8)):
                groups.append(sorted(rng.sample(range(128),rng.randint(1,32))))
            work=[]
            for _ in range(rng.randrange(32)):
                cuts=[sorted(rng.choices(range(len(g)+1),k=2)) for g in groups]
                work.append((rng.choice([True,False]),rng.randint(0,8),cuts))
            self.assertEqual(interval_check.optimize(groups,work),interval_sweep.optimize(groups,work))

    def test_general_clips_can_require_an_interior_split(self):
        groups=[[1],[0,1,2,3,4],[3]]
        clips=[(True,3,[(0,1),(1,2),(0,0)]),
               (True,3,[(0,0),(3,4),(0,1)]),
               (False,1,[(0,0),(1,3),(0,0)])]
        optimum=[(0,),(1,2,4,0,3),(0,)]
        for solver in (interval_check,interval_sweep):
            self.assertEqual(solver.optimize(groups,clips),(7,optimum))
        restricted=[(0,),prefix_check.arrange(5,1,3),(0,)]
        self.assertEqual(sum(q[1]*explicit(groups,restricted,q) for q in clips),8)

    def test_fourth_piece_at_finite_cap(self):
        for t in range(6):
            groups=sharp_witness(t)
            for weights in product(range(4),range(3),range(3),range(10)):
                a,b,d,c=weights
                need=c>2*(a+d) and b+(t+2)*(c-2*a-d)>a+d
                first=limit_score(groups,weights,3)
                all_orders=limit_score(groups,weights,4)
                self.assertEqual(all_orders<first,need)
                self.assertEqual(prefix_check.optimize(groups,weights)[0][0],all_orders)

        groups=sharp_witness(125)
        self.assertEqual(sum(map(len,groups)),256)
        self.assertEqual(limit_score(groups,(126,0,0,253),3),64894)
        self.assertEqual(limit_score(groups,(126,0,0,253),4),64893)

    def test_selection_contract(self):
        for work in [[(True,-1,[(0,1)])],[(True,1,[(1,0)])],[(True,1,[(0,2)])],[(True,2,[])]]:
            with self.assertRaises(ValueError):
                interval_check.optimize([[7]],work)
        with self.assertRaises(ValueError):
            interval_check.optimize([[3,3]],[])
        self.assertEqual(interval_check.optimize([[3]],[(False,5,[(1,1)])]),(0,[(0,)]))

    def test_archived_prefix_placements_and_cyclic_controls(self):
        from collections import Counter
        from pathlib import Path
        import axis_panel
        import turn_check

        root=Path(__file__).resolve().parent/"evidence"
        totals=Counter()
        paired=Counter()
        restricted=Counter()
        for k in (128,256):
            profiles=("0000","1155","c1115","1115","c1151","1151") if k==128 else ("0000","1155","1115","1151")
            for tag in ("witness","real","skew","wide"):
                if k==256 and tag=="witness":
                    continue

                def ledger(profile):
                    return root/f"prefix-{tag}-{k}-{profile}-v46.jsonl.gz"

                if tag!="witness":
                    old=root/f"turned-{tag}-{k}-0-v45.jsonl.gz"
                    def hashes(path):
                        return [r["image_sha256"] for r in axis_panel.records(path) if r.get("task")=="build"]
                    self.assertEqual(hashes(old),hashes(ledger("0000")))
                    totals["matching"]+=len(hashes(old))

                for profile in profiles:
                    path=ledger(profile)
                    header=next(axis_panel.records(path))
                    demand=list(map(int,profile.removeprefix("c")))
                    self.assertEqual(header["revision"],"5718711d12e039e700668979e1cb4081cd50aab1")
                    self.assertEqual(header["prefix_prices"],demand)
                    self.assertEqual(header["cyclic_only"],profile.startswith("c"))
                    totals["panels"]+=1
                    for record in axis_panel.replay(path):
                        totals["builds"]+=1
                        self.assertLessEqual(record["priced_after"],record["priced_before"])
                        if profile in ("0000","1155") or profile.startswith("c"):
                            self.assertEqual(record["expanded_parts"],0)
                        if tag=="witness" and record["layout"]=="occurrences":
                            if (record["case"],profile) in (("pieces","1115"),("transposed","1151")):
                                self.assertEqual((record["prefix_three"],record["prefix_four"]),(1024,1024))
                    if profile=="0000":
                        continue
                    for base,counts in [("0000",paired),("c"+profile,restricted)]:
                        if base not in profiles:
                            continue
                        actual=turn_check.compare(axis_panel.records(ledger(base)),axis_panel.records(path))
                        outcome=prefix_check.compare(axis_panel.records(ledger(base)),axis_panel.records(path))
                        self.assertEqual(actual["build"]["attempts"],outcome["attempts"])
                        self.assertLessEqual(outcome["cost_after"],outcome["cost_before"])
                        counts["cheaper"]+=outcome["cheaper"]
                        counts["builds"]+=outcome["attempts"]
                        for job in ("scan","peek","scan_physical","peek_physical"):
                            counts[job]+=actual[job]["requests"]
        self.assertEqual((totals["panels"],totals["builds"],totals["matching"]),(36,256,32))
        for group,n in ((paired,208),(restricted,64)):
            self.assertGreater(group["cheaper"],0)
            self.assertEqual(group["builds"],n)
            for task,width in (("scan",6),("peek",120)):
                self.assertEqual(group[task],width*n)
                self.assertEqual(group[task+"_physical"],width*n)
