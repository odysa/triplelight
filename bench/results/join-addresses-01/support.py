"""A separate all-slot support theorem checked without enumerating objectives."""
from collections import Counter, defaultdict
from itertools import product, combinations
import json


def support(lengths, c, d):
    """Construct extremal words by greedy row selection in each direction."""
    u=[]
    reduced=list(lengths)
    reduced.remove(d)
    reduced.sort(reverse=True)
    for h in range(len(lengths)+1):
        u.append(sum(min(h,v) for v in c)-sum(reduced[:h]))
    blocked=max(i for i,slack in enumerate(u) if slack==0)
    keys=[g for g,v in enumerate(c) if v>blocked]

    def basis(order):
        quotas=u.copy()
        chosen=[]
        for g in order:
            if len(chosen)==d:
                break
            if min(quotas[c[g]:])>0:
                chosen.append(g)
                for h in range(c[g],len(quotas)):
                    quotas[h]-=1
        if len(chosen)!=d:
            raise ValueError("infeasible row")
        return sorted(chosen)
    left=basis(keys)
    right=basis(reversed(keys))
    return [tuple(g for g in keys if lo<=g<=hi) for lo,hi in zip(left,right,strict=True)]


def cases(r,m):
    candidates=[row for k in range(1,m+1) for row in combinations(range(m),k)]
    classes=defaultdict(list)
    for matrix in product(candidates, repeat=r):
        word=sum(matrix,())
        c=tuple(word.count(i) for i in range(m))
        if min(c)>0:
            classes[tuple(map(len,matrix)),c].append(word)
    return classes


def check():
    counts=Counter()
    example=None
    dims=[*product(range(1,5),repeat=2),(2,5),(5,2),(3,5),(5,3)]
    for r,m in dims:
        for (lengths,c),words in cases(r,m).items():
            counts["matrices"]+=len(words)
            counts["margin_pairs"]+=1
            known={d:support(lengths,c,d) for d in set(lengths)}
            for slot,(expected,column) in enumerate(zip(sum((known[d] for d in lengths),[]),zip(*words),strict=True)):
                actual=tuple(sorted(set(column)))
                if expected!=actual:
                    raise ValueError(dict(lengths=lengths,c=c,slot=slot,want=actual,got=expected))
                counts["positions"]+=1
                counts["support_cardinality"]+=len(actual)
                counts["invariant_labels"]+=int(len(actual)==1)
                if actual[-1]-actual[0]+1>len(actual):
                    counts["support_has_holes_in_global_order"]+=1
                    if example is None:
                        example=dict(lengths=lengths,c=c,slot=slot,support=actual,words=words)
    if example is None:
        raise ValueError("expected a gap in unfiltered key order")
    return dict(dims=dims,counts=counts,example=example)


if __name__=="__main__":
    print(json.dumps(check(),indent=2,sort_keys=True))
