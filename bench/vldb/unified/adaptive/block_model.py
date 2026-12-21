"""Independent archive-prefix sets, simultaneous credits and exhaustive covers."""
from bisect import bisect_left
from collections import Counter
from functools import reduce
from operator import or_

from panel import require
from scale_panel import levels
from reach_oracle import decided
from reach_model import strips

MASK = (1<<64)-1


def bits(n):
    while n:
        bit = n & -n
        yield bit.bit_length()-1
        n -= bit


def union(masks):
    return reduce(or_,masks,0)


class Archive:
    def __init__(self,leaves,p):
        tree = list(levels(leaves))
        self.tree = []
        self.children = []
        self.offsets = []
        self.leaves = 0
        self.p = p

        def visit(h,i):
            cells = 0
            if h:
                for j in range(64*i,min(len(tree[h-1]),64*i+64)):
                    cells |= 1<<visit(h-1,j)
            at = len(self.tree)
            if not h:
                self.leaves |= 1<<at
            self.tree.append(tree[h][i])
            self.children.append(cells)
            before = self.offsets[-1] if self.offsets else 0
            self.offsets.append(before+tree[h][i].length)
            return at
        self.root = visit(len(tree)-1,0)

    def cost(self,mask):
        return sum(self.tree[i].length for i in bits(mask))

    def required(self,side,labels):
        values = sorted(labels)
        result = 1<<self.root
        a = 2*side
        for k,d in enumerate(self.tree[:-1]):
            if d.low[1]<=self.p<=d.high[1]:
                pos = bisect_left(values,d.low[a])
                if pos<len(values) and values[pos]<=d.high[a]:
                    result |= 1<<k
        return result

    def all_layers(self,steps):
        return [[[self.required(d,v) for v in root] for root in side] for d,side in enumerate(steps)]


def constraints(required,pairs,distance):
    prefixes = []
    for side in required:
        prefixes.append([])
        for root in side:
            prefix = [0]
            for layer in root:
                prefix.append(prefix[-1]|layer)
            prefixes[-1].append(prefix)
    forced = 0
    clauses = set()
    for i,j in {(i,j) for i,j,_ in pairs}:
        d = distance[i][j]
        steps = [(k,d+1-k) for k in range(1,d+1)] if d else [(-1,-1)]
        for a,b in steps:
            x,y = prefixes[0][i][a],prefixes[1][j][b]
            clauses.add((x,y))
            forced |= x&y
    residual = {(a&~forced,b&~forced) for a,b in clauses if a&~forced and b&~forced}
    return forced,residual


def exact(archive,forced,residual):
    """Branch on which entire prefix a feasible cover pays."""
    best = union(a for a,_ in residual)
    high = archive.cost(best)
    seen = set()
    def search(paid,price):
        nonlocal best,high
        if price>=high or paid in seen:
            return
        seen.add(paid)
        choices = set()
        for x,y in residual:
            a,b = x&~paid,y&~paid
            if a and b:
                choices.add((a,b))
        if not choices:
            high,best=price,paid
            return
        masks = {z for a,b in choices for z in (a,b)}
        fee = {z:archive.cost(z) for z in masks}
        left,right = max(choices,key=lambda pair:(min(map(fee.get,pair)),*pair))
        for z in sorted((left,right),key=fee.get):
            search(paid|z,price+fee[z])
    search(0,0)
    require(all((a&~best)==0 or (b&~best)==0 for a,b in residual),"invalid block cover")
    return dict(optimum=archive.cost(forced|best),forced=archive.cost(forced),
                constraints=len(residual),branches=len(seen),blocks=list(bits(forced|best)))


def credit(archive,available,paid,front,pairs,force,stage):
    """Reproduce the online purchases using independent precomputed masks."""
    offered = available
    def match(a,b):
        nonlocal available
        x,y = a.bit_length()-1,b.bit_length()-1
        charge = min(archive.tree[v].length-paid[v] for v in (x,y))
        require(charge>0,"credit on settled node")
        for v in {x,y}:
            paid[v]+=charge
            if paid[v]==archive.tree[v].length:
                available &= ~(1<<v)
                del paid[v]
        stage["dual"]+=charge
        if x==y:
            stage["forced"]+=charge
        for v in (archive.offsets[x],archive.offsets[y],charge):
            h=stage["digest"]^v
            stage["digest"]=((h<<23|h>>41)*0x9e3779b97f4a7c15)&MASK
    if force:
        direct = union(front[0][i]&front[1][j] for i,j in pairs)&available
        for k in bits(direct):
            match(1<<k,1<<k)
    for i,j in pairs:
        while (a:=front[0][i]&available) and (b:=front[1][j]&available):
            match(a&-a,b&-b)
    return offered^available


def schedule(archive,trial,required,physical,method):
    _,_,pairs,distance,layers,graph = trial
    stops = [[len(s) for s in side] for side in layers]
    depth = [[0]*len(side) for side in layers]
    cache = 0
    visible = 1<<archive.root
    metrics = Counter(bytes=28,images=0,directory=28,seeks=1,leaves=0,layers=0,
                      entries=0,budget=0,terminals=0,decoded=0)
    credits = Counter()
    records = []
    while True:
        requests = []
        active = [0,0]
        for i,j,_ in pairs:
            if method=="cache" and (active[0]>>i&1 or active[1]>>j&1):
                continue
            if not decided(depth,stops,distance,i,j):
                requests.append((i,j))
                active[0]|=1<<i
                active[1]|=1<<j
        if not requests:
            break
        front = [{i:required[d][i][depth[d][i]] for i in bits(active[d])} for d in range(2)]
        considered = visible & union(mask for side in front for mask in side.values())
        offered = considered&~cache
        advance = [sum(1<<i for i,mask in side.items() if not mask&~cache) for side in front]
        if method=="cache" and offered:
            advance=[0,0]
        row = dict(active=active,advance=advance,missing=offered.bit_count(),opened=0,
                   paid=0,dual=0,forced=0,residual=sum(credits.values()),digest=0,
                   visited=considered.bit_count(),executed=0)
        if any(advance):
            frontier=[set(),set()]
            needed=0
            for d in range(2):
                for i in bits(advance[d]):
                    frontier[d].update(layers[d][i][depth[d][i]])
                    needed |= front[d][i]
                    depth[d][i]+=1
                    metrics.update(layers=1)
                metrics.update(decoded=sum(len(graph[d].get(x,())) for x in frontier[d]))
            row["executed"]=(needed&archive.leaves).bit_count()
            for k in bits(needed&archive.leaves):
                if physical[k]:
                    xs,ys,n,words,b = physical[k]
                    if not xs.isdisjoint(frontier[0]) or not ys.isdisjoint(frontier[1]):
                        metrics.update(entries=n,budget=b*words,terminals=words)
        else:
            selected = offered if method=="cache" else credit(
                archive,offered,credits,front,requests,method=="shared",row)
            require(selected>0 and selected&cache==0,"invalid opening")
            row.update(opened=selected.bit_count(),paid=archive.cost(selected),residual=sum(credits.values()))
            visible |= union(archive.children[i] for i in bits(selected))
            cache |= selected
            metrics.update(bytes=row["paid"],seeks=row["opened"],
                           images=archive.cost(selected&archive.leaves),
                           leaves=(selected&archive.leaves).bit_count(),
                           directory=archive.cost(selected&~archive.leaves))
        records.append(row)
    return dict(rounds=records,metrics=metrics)


def forecast(source,leaves,cap,mode,trial):
    packet,_,pairs,distance,layers,_ = trial
    archive = Archive(leaves,packet["predicate"])
    required = archive.all_layers(layers)
    forced,residual = constraints(required,pairs,distance)
    oracle = exact(archive,forced,residual)
    views = list(strips(source,packet["predicate"],packet["rows"],cap,mode))
    physical = dict(zip(bits(archive.leaves),views,strict=True))
    answer = [k for k,(i,j,_) in enumerate(pairs) if distance[i][j]]
    result = dict(oracle=oracle,accepted=answer)
    for method in ("cache","pair","shared"):
        result[method]=schedule(archive,trial,required,physical,method)
    return result
