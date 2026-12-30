"""All prefix decisions for arbitrary unions of allowed label intervals.

Uses an extremal row, a clamped linear potential test and a rank-overlap test.
No equalities-only assumption on label weights.
"""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from itertools import accumulate

from interval import extremes


def combine(a,b):
    if a is None:
        return b
    if b is None:
        return a
    return min(a[0],b[0]),max(a[1],b[1])


class Bounds:
    def __init__(self,values):
        self.n = len(values)
        tree = [None]*self.n + values
        self.tree = tree
        for i in range(self.n-1,0,-1):
            tree[i] = combine(tree[i*2],tree[i*2+1])

    def query(self,left,right):
        left += self.n
        right += self.n
        result = None
        while left<right:
            if left&1:
                result = combine(result,self.tree[left])
                left += 1
            if right&1:
                right -= 1
                result = combine(result,self.tree[right])
            left >>= 1
            right >>= 1
        return result


class SupportRanges:
    """Each row support is a concatenation of SCC slices and fixed singletons."""
    def __init__(self,model,groups,lo,hi):
        self.data = []
        self.pieces = []
        self.positions = []
        self.crossings = []
        offsets = {}
        where = [0]*model.m
        for c,terms in groups.items():
            offsets[c] = len(self.data)
            for g in terms:
                where[g] = len(self.data)
                self.data.append(g)
        for t,row in enumerate(model.rows):
            c = model.comp[model.m+t]
            base = offsets[c]
            terms = groups[c]
            fixed = [x for x in row if model.comp[x]!=c]
            first = len(self.pieces)
            def insert(a,b):
                i,j = bisect_left(terms,a),bisect_left(terms,b)
                if i<j:
                    self.pieces.append((base+i,base+j))
            j = 0
            for a,b in model.ranges[t]:
                while j<len(fixed) and fixed[j]<b:
                    x = fixed[j]
                    insert(a,x)
                    self.pieces.append((where[x],where[x]+1))
                    a = x+1
                    j += 1
                insert(a,b)
            keys = [self.data[a] for a,_ in self.pieces[first:]]

            def window(x,y):
                i = first+bisect_right(keys,x)-1
                j = first+bisect_right(keys,y)-1
                assert first<=i<=j
                a,b = where[x],where[y]+1
                if i==j:
                    return ((a,b),),None
                ranges = ((a,self.pieces[i][1]),(self.pieces[j][0],b))
                return ranges,(i+1,j) if i+1<j else None

            for k,(x,y) in enumerate(zip(lo[t],hi[t])):
                self.positions.append(window(x,y))
                if k>0 and x<=hi[t][k-1]:
                    self.crossings.append((model.offsets[t]+k,window(x,hi[t][k-1])))

    def price(self,w,bad):
        primary = Bounds([(w[g],w[g]) for g in self.data])
        secondary = Bounds([primary.query(a,b) for a,b in self.pieces])

        def query(window):
            ranges,other = window
            result = None
            for a,b in ranges:
                result = combine(result,primary.query(a,b))
            if other:
                result = combine(result,secondary.query(*other))
            assert result is not None
            return result

        for i,part in self.crossings:
            a,b = query(part)
            if a!=b:
                bad[i] = True
        return tuple(query(part)[0] for part in self.positions)


class Potentials:
    """Undoable additive potentials. A successful merge changes only one root."""
    def __init__(self,m):
        self.parent = list(range(m))
        self.distance = [0]*m
        self.size = [1]*m
        self.changes = []

    def find(self,g):
        delta = 0
        while g!=self.parent[g]:
            delta += self.distance[g]
            g = self.parent[g]
        return g,delta

    def constrain(self,g,h,d):
        # potential(h)-potential(g) = d
        a,u = self.find(g)
        b,v = self.find(h)
        gap = d+u-v
        if a==b:
            return gap==0
        if self.size[a]<self.size[b]:
            a,b,gap = b,a,-gap
        self.changes.append(b)
        self.parent[b] = a
        self.distance[b] = gap
        self.size[a] += self.size[b]
        return True

    def undo(self,size):
        while len(self.changes)>size:
            b = self.changes.pop()
            self.size[self.parent[b]] -= self.size[b]
            self.parent[b] = b
            self.distance[b] = 0


class Timeline:
    def __init__(self,n):
        self.n = n
        self.size = 1<<n.bit_length()
        self.tree = [[] for _ in range(self.size*2)]
        self.events = 0

    def add(self,start,stop,g,h,via):
        assert 0<=start<=stop<=self.n
        edge = (g,h,via)
        self.events += 1
        a = start+self.size
        b = stop+self.size+1
        while a<b:
            if a&1:
                self.tree[a].append(edge)
                a += 1
            if b&1:
                b -= 1
                self.tree[b].append(edge)
            a >>= 1
            b >>= 1

    def test(self,w,bad):
        dsu = Potentials(len(w))

        def dfs(i,start,stop):
            if start>self.n:
                return
            mark = len(dsu.changes)
            for g,h,f in self.tree[i]:
                if not dsu.constrain(g,h,w[f]-w[g]):
                    for j in range(start,min(stop,self.n+1)):
                        bad[j] = True
                    break
            else:
                if stop-start>1:
                    mid = (start+stop)//2
                    dfs(i*2,start,mid)
                    dfs(i*2+1,mid,stop)
            dsu.undo(mark)

        dfs(1,0,self.size)


def sparse_timeline(model,groups,hi):
    """Only the first/last appearances of a consecutive pair and its crossings."""
    events = Timeline(model.n)
    all_spans = defaultdict(list)
    pairs = {}

    def admit(g,h,first,last):
        a,b = pairs.get((g,h),(first,last))
        pairs[g,h] = min(a,first),max(b,last)

    for t,allowed in enumerate(model.ranges):
        c = model.comp[model.m+t]
        terms = groups[c]
        starts,stops = [],[]
        for a,b in allowed:
            i,j = bisect_left(terms,a),bisect_left(terms,b)
            if i<j:
                if stops:
                    admit(terms[stops[-1]-1],terms[i],t,t)
                starts.append(i)
                stops.append(j)
                all_spans[c].append((t,i,j))

        # A crossing event is a fixed resident strictly between the two
        # consecutive eligible internal terms.
        for k,q in enumerate(hi[t],1):
            if model.comp[q]==c:
                continue
            i = bisect_left(terms,q)
            a = bisect_left(starts,i)-1
            b = bisect_right(stops,i)
            if a>=0 and b<len(stops):
                g = terms[min(i,stops[a])-1]
                h = terms[max(i,starts[b])]
                assert g<q<h
                events.add(model.offsets[t]+k,model.offsets[t]+k,g,h,q)

    for c,spans in all_spans.items():
        terms = groups[c]
        first = extremes(len(terms),spans)
        last = extremes(len(terms),reversed(spans))
        for i,(a,b) in enumerate(zip(first,last)):
            if a is not None:
                admit(terms[i],terms[i+1],a,b)

    for (g,h),(f,l) in pairs.items():
        zerostop = model.offsets[l]+bisect_right(hi[l],g)
        fullstart = model.offsets[f]+bisect_left(hi[f],h)+1
        events.add(0,zerostop,g,h,g)
        events.add(fullstart,model.n,g,h,h)
    return events


class General:
    def __init__(self,model,extrema=None):
        lo,hi = model.extremes() if extrema is None else extrema
        groups = defaultdict(list)
        for g,c in enumerate(model.comp):
            if g<model.m:
                groups[c].append(g)
            else:
                groups.setdefault(c,[])
        self.timeline = sparse_timeline(model,groups,hi)
        self.support = SupportRanges(model,groups,lo,hi)
        self.word = model.word

    def price(self,w):
        assert all(v>=0 for v in w)
        bad = [False]*(len(self.word)+1)
        self.timeline.test(w,bad)
        minima = self.support.price(w,bad)
        witness = tuple(accumulate((w[g] for g in self.word),initial=0))
        return witness,tuple(None if flag else v for flag,v in zip(bad,witness)),minima
