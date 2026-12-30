"""Positive and negative controls for the degree-only join contract."""
from audit import examples, unpack, wire
from codec import check, encode
from seek import Reader


def certificate(graph):
    roster, views = unpack(wire(graph))
    return tuple(encode(roster,side,"degree",view)[0]
                 for side,view in zip(("s","o"),views,strict=True))


def counts(images):
    readers = [Reader(blob) for blob in images]
    keys = set().union(*(reader.keys() for reader in readers))
    same = [0,0,0]
    any_predicate = [0,0,0]
    for key in sorted(keys):
        weights = []
        for reader in readers:
            row, _ = reader.find(key)
            if row is None:
                weights.append({})
            else:
                ids, degrees, _ = row
                weights.append(dict(zip(ids,degrees,strict=True)))
        s,o = weights
        for i,(left,right) in enumerate(((s,s),(o,o),(s,o))):
            same[i] += sum(n*right.get(p,0) for p,n in left.items())
            any_predicate[i] += sum(left.values())*sum(right.values())
    return (*same,*any_predicate)


def reference(graph):
    ss = oo = so = all_ss = all_oo = all_so = 0
    triples = set(graph)
    for a,p,b in triples:
        for c,q,d in triples:
            if a == c:
                all_ss += 1
                ss += p == q
            if b == d:
                all_oo += 1
                oo += p == q
            if a == d:
                all_so += 1
                so += p == q
    return ss, oo, so, all_ss, all_oo, all_so


def co_leaf(graph):
    return sum((s,1,o) in graph for s,p,o in graph if p==0)


if __name__ == "__main__":
    for name,edges in examples():
        result = counts(certificate(edges))
        check(result == reference(edges),"degree join mismatch")
        print(name,*result,sep="\t")
    # Identical per-role support maps and degrees. Equality of both endpoint
    # variables cannot be evaluated by multiplying marginal degrees.
    shared = {(0,0,2),(1,0,3)}
    aligned = shared | {(0,1,2),(1,1,3)}
    crossed = shared | {(0,1,3),(1,1,2)}
    check(certificate(aligned) == certificate(crossed),"changed metadata")
    check(co_leaf(aligned)==2 and co_leaf(crossed)==0,"reused leaf")
    print("equal_leaf",2,0,sep="\t")
