"""Differential oracle. Enumerate all fillings without residual graphs."""
import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from itertools import chain, combinations, combinations_with_replacement, product
from math import comb, prod
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certify import certificate, invariant


def expected(m, alternatives):
    # Two symbols appearing at the same sorted position must have
    # equal weights. Take the equivalence closure with explicit sets.
    sets = [set([g]) for g in range(m)]
    for values in alternatives:
        for x,y in zip(chain(*alternatives[0]),chain(*values),strict=True):
            if sets[x] is sets[y]:
                continue
            union = sets[x] | sets[y]
            for z in union:
                sets[z] = union
    return tuple(map(min,sets))


def subsets(d):
    return chain.from_iterable(combinations(d,j) for j in range(len(d)+1))


def check(m, allowed, fills, intervals, counts, all_first=True):
    classes = defaultdict(list)
    for rows in fills:
        supplies = [0]*m
        for g in chain(*rows):
            supplies[g] += 1
        key = (tuple(map(len,rows)),tuple(supplies))
        classes[key].append(rows)

    counts['domain_families'] += 1
    counts['assignments'] += sum(map(len,classes.values()))
    counts['supply_profiles'] += len(classes)
    for (sizes, demand), choices in classes.items():
        truth = expected(m,choices)
        if len(choices)>1:
            counts['ambiguous_profiles'] += 1
        if len(set(truth)) == m:
            counts['free_weight_profiles'] += 1
        if len(set(truth[g] for g,c in enumerate(demand) if c))>1:
            counts['multiple_weight_classes'] += 1
        for rows in (choices if all_first else choices[:1]):
            domains = [(d[0],d[-1]+1) for d in allowed] if intervals else allowed
            actual = certificate(m,domains,rows,intervals=intervals)
            if actual != truth:
                raise AssertionError((m,allowed,rows,sizes,demand,truth,actual,choices[:4]))
            counts['certificates'] += 1

def exhaust(m,holes,intervals):
    counts = Counter()
    possible = [d for d in subsets(range(m))
                if d and (not intervals or d[-1]-d[0]+1 == len(d))]
    # Gap permutations relabel operators and never change a constraint.
    for domains in combinations_with_replacement(possible,holes):
        fills=product(*(subsets(d) for d in domains))
        check(m,domains,fills,intervals,counts)
    return counts


def stress(n):
    counts = Counter()
    rng = random.Random(850)
    while counts['domain_families'] < n:
        m = rng.randrange(3,12)
        gaps = rng.randrange(2,8)
        intervals = rng.choice([False,True])
        domains = []
        for _ in range(gaps):
            a,b=sorted(rng.sample(range(m),2))
            d = tuple(range(a,b+1))
            if not intervals and len(d)>2:
                d = (a,)+tuple(x for x in d[1:-1] if rng.randrange(2))+(b,)
            domains.append(d)
        sizes = [rng.randrange(1,len(d)+1) for d in domains]
        k = prod(comb(len(d),s) for d,s in zip(domains,sizes,strict=True))
        if not 4 <= k <= 512:
            continue
        fills=product(*(combinations(d,s) for d,s in zip(domains,sizes,strict=True)))
        check(m,domains,fills,intervals,counts)
    return counts

def examples():
    # Independent bands at one articulation gap. All arcs are mobile
    # and in one SCC, yet two distinct signatures are admissible.
    d=((0,4),(0,2),(2,4))
    rows=((0,3),(1,),(2,))
    if certificate(4,d,rows) != (0,0,2,2):
        raise AssertionError("disconnected weights at an articulation")
    # Two disjoint exchanges invisible one at a time, but simultaneous
    # exchanges reverse the weight order 01 => 10.
    allowed=((0,1,2,3),(0,2),(1,3))
    classes=certificate(4,allowed,((0,3),(2,),(1,)),intervals=False)
    if classes!=(0,0,0,0) or invariant(classes,(0,1,0,1)):
        raise AssertionError("crossing")
    # Label 1 occurs in both rows in all fillings. Requiring
    # equality only for the mobile labels 0 and 2 misses its shift.
    rows=((0,1),(1,2))
    classes=certificate(3,((0,3),(0,3)),rows)
    if invariant(classes,(7,9,7)) or classes!=(0,0,0):
        raise AssertionError("fixed interior")
    if certificate(3,((0,3),(1,1)),((0,1,2),()))!=(0,1,2):
        raise AssertionError("empty fixed gap")
    if invariant((0,0),((1,2),(1,1))):
        raise AssertionError("signature vector")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--small",action="store_true")
    opt=p.parse_args()
    examples()
    sizes = [(3,3,False),(3,3,True)]
    if not opt.small:
        sizes += [(4,3,False),(4,4,True),(5,2,False),(5,3,True)]
    for m,r,i in sizes:
        print(json.dumps(dict(labels=m,gaps=r,intervals=i,**exhaust(m,r,i)), sort_keys=True),flush=True)
    print(json.dumps(dict(randomized=True,**stress(10 if opt.small else 1200)),sort_keys=True),flush=True)


if __name__=="__main__":
    main()
