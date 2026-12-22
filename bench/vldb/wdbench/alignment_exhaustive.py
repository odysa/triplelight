"""Compare all legal partitions of small irregular integer sequences with both solvers."""
from collections import Counter
from itertools import accumulate, product
import json

from aligned_groups import Counts, select
from alignment_study import certify
from audit_pack import require


def legal(axis,cap):
    n = len(axis)-1
    for bits in range(1<<(n-1)):
        boundaries = [0]+[i for i in range(1,n) if bits & 1<<(i-1)]+[n]
        spans = list(zip(boundaries,boundaries[1:]))
        if all(axis[b]-axis[a] <= cap for a,b in spans):
            yield spans


def exhaustive(stop=6):
    certified = Counter()
    for n in range(1,stop+1):
        for weights in product((1,2,3),repeat=n):
            axis = list(accumulate(weights,initial=0))
            for cap in range(max(weights),sum(weights)+1):
                possible = list(legal(axis,cap))
                for a in range(n):
                    for b in range(a+1,n+1):
                        row = certify(axis,(0,a,b,n),cap)
                        q = Counts(*row[:6])
                        labels = [0]*a+[1]*(b-a)+[2]*(n-b)
                        exact = [n+1]*5
                        for spans in possible:
                            sizes = (len(set(labels[i:j])) for i,j in spans)
                            slices = sum(s for s in sizes if s>1)
                            exact[slices] = min(len(spans),exact[slices])
                        limits = list(accumulate(exact,min))
                        require(row[8:] == limits,"coverage mismatch")
                        for budget in (q.total,q.total+1,q.total+2):
                            option = select(q,budget)
                            cost = min(d for d,c in enumerate(exact) if c<=budget)
                            require(option[1:] == (exact[cost],cost),"optimality failure")
                        certified["cases"] += 1
                        certified["partitions"] += len(possible)
                        certified[f"minimum_{select(q,q.total).descriptors}"] += 1
                        if min(row[6:8]) > select(q,q.total).descriptors:
                            certified["beats_both"] += 1
    return dict(certified)


if __name__ == "__main__":
    print(json.dumps(exhaustive(),indent=2,sort_keys=True))
