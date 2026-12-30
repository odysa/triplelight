"""At most N equality intervals certifying every prefix for convex gaps."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import accumulate


class Blocks:
    """Disjoint consecutive blocks, with explicit right endpoint."""
    def __init__(self,n):
        self.parent = list(range(n))
        self.size = [1]*n
        self.last = list(range(n))

    def root(self,g):
        while self.parent[g]!=g:
            self.parent[g] = self.parent[self.parent[g]]
            g = self.parent[g]
        return g

    def right(self,g):
        return self.last[self.root(g)]

    def merge(self,x,y):
        a,b = self.root(x),self.root(y)
        if a==b:
            return
        if self.size[a]<self.size[b]:
            a,b = b,a
        self.parent[b] = a
        self.size[a] += self.size[b]
        self.last[a] = max(self.last[a],self.last[b])


def extremes(n,spans):
    out = [None]*(n-1)
    blocks = Blocks(n)
    for i,a,b in spans:
        if a>=b-1:
            continue
        j = blocks.right(a)
        while j<b-1:
            out[j] = i
            blocks.merge(j,j+1)
            j = blocks.right(j)
    return out


def compile_records(model,lo,hi):
    labels = defaultdict(list)
    spans = defaultdict(list)
    for g in range(model.m):
        labels[model.comp[g]].append(g)
    for i,allowed in enumerate(model.ranges):
        if not allowed:
            continue
        assert len(allowed)==1, "requires convex eligibility"
        a,b = allowed[0]
        comp = model.comp[model.m+i]
        group = labels[comp]
        start,stop = bisect_left(group,a),bisect_left(group,b)
        spans[comp].append((i,start,stop))

    offsets = model.offsets
    records = []
    for comp,inside in spans.items():
        terms = labels[comp]
        if len(terms)<2:
            continue
        first = extremes(len(terms),inside)
        last = extremes(len(terms),reversed(inside))
        for j,(g,h) in enumerate(zip(terms,terms[1:])):
            f,l = first[j],last[j]
            if f==l:
                continue
            start = offsets[f]+bisect_left(hi[f],h)+1
            stop = offsets[l]+bisect_right(lo[l],g)-1
            assert offsets[f]<start<=offsets[f+1]<=offsets[l]<=stop<offsets[l+1]
            records.append((start,stop,g,h))
        for t,a,b in inside:
            for q in model.rows[t]:
                if model.comp[q]==comp:
                    continue
                start = offsets[t]+bisect_left(hi[t],q)+1
                stop = offsets[t]+bisect_left(lo[t],q)
                if start<=stop:
                    j = bisect_left(terms,q)-1
                    assert a<=j<b-1 and first[j]<last[j]
                    other = terms[j] if t<last[j] else terms[j+1]
                    records.append((start,stop,q,other))

    assert len(records)<=max(0,model.n-1)
    return tuple(records),labels


class Supports:
    """Min over slot supports via two intervals and offline monotone-stack RMQ."""
    def __init__(self,model,lo,hi,groups):
        self.data = []
        self.n = model.n
        self.queries = [[] for _ in range(sum(map(len,groups.values()))+model.n)]
        self.base = {}
        for group,terms in groups.items():
            self.base[group] = len(self.data)
            self.data.extend(terms)

        def add(base,terms,a,b,i):
            left,right = bisect_left(terms,a),bisect_right(terms,b)
            if left<right:
                self.queries[base+right-1].append((base+left,i))

        for t,row in enumerate(model.rows):
            group = model.comp[model.m+t]
            pos = len(self.data)
            self.data.extend(row)
            for j,(a,b) in enumerate(zip(lo[t],hi[t])):
                slot = model.offsets[t]+j
                add(pos,row,a,b,slot)
                if group in groups:
                    add(self.base[group],groups[group],a,b,slot)
        assert len(self.queries)==len(self.data)

    def minimum(self,w):
        blocks = Blocks(len(self.data))
        values = [w[g] for g in self.data]
        out = [None]*self.n
        stack = []
        for j,x in enumerate(values):
            while stack and values[stack[-1]]>=x:
                blocks.merge(stack.pop(),j)
            stack.append(j)
            for left,i in self.queries[j]:
                y = values[blocks.right(left)]
                if out[i] is None or y<out[i]:
                    out[i] = y
        assert all(v is not None for v in out)
        return tuple(out)


def prefix_values(word,w,records):
    delta = [0]*(len(word)+2)
    for a,b,g,h in records:
        if w[g]!=w[h]:
            delta[a] += 1
            delta[b+1] -= 1
    values = accumulate((w[g] for g in word),initial=0)
    return tuple(None if bad else value for bad,value in zip(accumulate(delta),values))


def answer(witness,certified,minima,ordinal):
    """Return (slot,offset), None if ambiguous, or () at exhaustion."""
    assert ordinal>=0
    i = bisect_right(witness,ordinal)-1
    if i==len(minima):
        return ()
    if certified[i] is None:
        return None
    off = ordinal-certified[i]
    return (i,off) if off<minima[i] else None


class Certificate:
    def __init__(self,model,extrema=None):
        lo,hi = model.extremes() if extrema is None else extrema
        self.records,labels = compile_records(model,lo,hi)
        self.word = model.word
        self.rmq = Supports(model,lo,hi,labels)

    def price(self,w):
        assert all(v>=0 for v in w)
        return (tuple(accumulate((w[g] for g in self.word),initial=0)),
                prefix_values(self.word,w,self.records),
                self.rmq.minimum(w))
