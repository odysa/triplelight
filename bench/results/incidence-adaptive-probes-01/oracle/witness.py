"""A finite adversarial subset at t=3. Its minimax cost lower-bounds the full problem."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exact import Worlds, check, packed, spectrum


def subset(t):
    upper=range(2*t)
    lows=range(t,3*t+1)
    for p in range(t):
        for q in range(t,2*t):
            neighbors=[i for i in upper if i not in (p,q)][:t]
            for exceptional in lows:
                other=[v for v in lows if v!=exceptional]
                base=[(1<<t)-1 for i in upper]+[1<<exceptional]
                offset=0
                for i in upper:
                    if i in neighbors:
                        base[i] |= 1<<exceptional
                    degree=t+1+(i<t)-(i in neighbors)
                    for k in range(degree):
                        base[i] |= 1<<other[(offset+k)%(2*t)]
                    offset+=degree
                yield tuple(base)
                for j in range(t):
                    for hole in (p,q):
                        high=base.copy()
                        high[hole] ^= (1<<j)|(1<<exceptional)
                        high[-1]=1<<j
                        yield tuple(high)


def fixed(worlds):
    # Distinguish every pair of supplied matrices with different F values.
    clauses=set()
    for i,a in enumerate(worlds.responses):
        for j in range(i):
            if worlds.answers[i]!=worlds.answers[j]:
                clauses.add(sum(1<<k for k,(x,y) in
                                enumerate(zip(a,worlds.responses[j],strict=True)) if x!=y))
    cuts=sorted(clauses,key=int.bit_count)
    costs=[0]*(worlds.both+1)
    for p in range(1,worlds.both+1):
        bit=p&-p
        costs[p]=costs[p-bit]+worlds.price[bit.bit_length()-1]
    result={}
    for name,allowed in worlds.axes.items():
        order=sorted((p for p in range(len(costs)) if not p&~allowed),key=costs.__getitem__)
        best=next(p for p in order if all(p&d for d in cuts))
        result[name]=[costs[best],best]
    return result


def main():
    t=3
    rows=(2*t+2,)*t+(2*t+1,)*t+(1,)
    cols=(2*t,)*t+(t+1,)*(2*t+1)
    sample=tuple(sorted(set(subset(t))))
    worlds=Worlds(rows,cols,sample)
    paid=fixed(worlds)
    lower={fee:{axis:worlds.optimize(axis,fee) for axis in worlds.axes}
           for fee in ("whole","dynamic")}
    check(paid['both'][0]==18 and lower['whole']['both']['worst']==7,
          "joint adversarial lower bounds")
    return dict(provenance="subset only",rows=rows,cols=cols,count=len(sample),
                sample_sha256=sha256(packed(sample)).hexdigest(),
                answers=spectrum(Counter(worlds.answers)),fixed=paid,lower_bounds=lower)


if __name__=="__main__":
    sys.stdout.buffer.write(packed(main())+b"\n")
