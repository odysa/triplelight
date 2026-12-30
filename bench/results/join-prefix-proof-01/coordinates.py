"""Exact recovery with some forward labels and some reverse ordinals known."""
from bisect import bisect_right
from itertools import chain
from certify import Classes, certificate


def disclosure(rows, visible=(), ranked=()):
    """Return observable forward labels and (object, ordinal) coordinates."""
    observed = {}
    forward, inverse = set(visible), set(ranked)
    freq = {}
    for i,g in enumerate(chain(*rows)):
        k = freq.get(g,0)
        freq[g] = k+1
        if i in forward or i in inverse:
            observed[i] = (g,k if i in inverse else None)
    if set(observed) != forward | inverse:
        raise ValueError("invalid slot")
    return tuple(sorted(observed.items()))


def recoverable(m, rows, visible=(), ranked=()):
    """Return the necessary and sufficient weight equalities.

    rows provides any witness and the public subject run lengths. All
    ordinals are local to this block. The address of a ranked entry is
    stronger information than seeing the same object in the forward list.
    """
    if not 1 <= m <= 128:
        raise ValueError("unsupported label count")
    if any(tuple(row) != tuple(sorted(set(row))) or
           any(g < 0 or g >= m for g in row) for row in rows):
        raise ValueError("invalid subject run")
    observed = dict(disclosure(rows,visible,ranked))
    if not observed:
        return certificate(m,[(0,m)]*len(rows),rows)
    # A known occurrence number splits the column supply into
    # independent pieces before and after the observed position.
    cuts = [[] for _ in range(m)]
    for slot,(g,j) in observed.items():
        if j is not None:
            cuts[g].append(slot)
    base = []
    nlabels = 0
    for column in cuts:
        base.append(nlabels)
        nlabels += 1+len(column)
    aliases = [g for g,col in enumerate(cuts) for _ in range(len(col)+1)]

    domains = []
    fill = []
    start = 0
    for row in rows:
        lo = start
        first = 0
        for rank,g in enumerate((*row,m)):
            pos = start+rank
            if g != m and pos not in observed:
                continue
            if lo < pos:
                def rename(x, begin=lo):
                    return base[x]+bisect_right(cuts[x], begin)
                domains.append(tuple(rename(x) for x in range(first,g)))
                fill.append(tuple(rename(x) for x in row[lo-start:rank]))
            lo = pos+1
            first = g+1
        start += len(row)
    internal = certificate(nlabels,domains,fill,intervals=False)
    out = Classes(m)
    for x,c in enumerate(internal):
        out.equate(aliases[x],aliases[c])
    return out.names()
