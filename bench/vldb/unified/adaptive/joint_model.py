"""Exact combined cost oracle with shared archive and private layer prices."""
from collections import defaultdict

from block_model import bits, constraints, union
from panel import require
from reach_oracle import Network,decided


def thresholds(stops,pairs,distance):
    limits = [[0]*len(side) for side in stops]
    edges = set()
    for i,j in {(i,j) for i,j,_ in pairs}:
        d = distance[i][j]
        for side,k in enumerate((i,j)):
            h = d or stops[side][k]
            require(h<=stops[side][k],"infeasible threshold")
            limits[side][k]=max(limits[side][k],h)
        if d:
            edges.update(((0,i,k),(1,j,d+1-k)) for k in range(1,d+1))
        else:
            edges.add(((0,i,stops[0][i]),(1,j,stops[1][j])))
    return limits,sorted(edges)


def supports(required,limits,forced):
    """Merge identical first-use signatures, preserving their total price."""
    labels = defaultdict(list)
    for side,roots in enumerate(required):
        for i,layers in enumerate(roots):
            seen=forced
            for k,mask in enumerate(layers[:limits[side][i]],1):
                for block in bits(mask&~seen):
                    labels[block].append((side,i,k))
                seen|=mask
    merged=defaultdict(int)
    for block,entries in labels.items():
        merged[tuple(entries)]|=1<<block
    return sorted(merged.items())


class Cut:
    def __init__(self,archive,required,pairs,distance):
        self.archive = archive
        self.required = required
        self.distance = distance
        self.pairs = pairs
        self.stops = [[len(layer) for layer in side] for side in required]
        self.limits,self.edges = thresholds(self.stops,pairs,distance)
        self.forced,_ = constraints(required,pairs,distance)
        self.groups = supports(required,self.limits,self.forced)
        self.cost = [archive.cost(mask) for _,mask in self.groups]
        self.mixed = {i for i,(labels,_) in enumerate(self.groups) if labels[0][0]!=labels[-1][0]}

    def bill(self,depth,prices):
        blocks = union(mask for d in range(2) for i,k in enumerate(depth[d])
                       for mask in self.required[d][i][:k])
        work = sum(sum(prices[d][i][:k]) for d in range(2) for i,k in enumerate(depth[d]))
        require(all(decided(depth,self.stops,self.distance,i,j) for i,j,_ in self.pairs),"bad combined prefix")
        require(blocks&self.forced==self.forced,"missing mandatory block")
        return self.archive.cost(blocks),work

    def relax(self,prices,hard,selected,rejected):
        graph = Network()
        forced = self.archive.cost(self.forced)
        for side,roots in enumerate(self.limits):
            for i,h in enumerate(roots):
                for k in range(1,h+1):
                    layer=(side,i,k)
                    fee=prices[side][i][k-1]
                    if not side:
                        graph.add("source",layer,fee)
                        if k>1:
                            graph.add((side,i,k-1),layer,hard)
                    else:
                        graph.add(layer,"sink",fee)
                        if k>1:
                            graph.add(layer,(side,i,k-1),hard)
        for x,y in self.edges:
            graph.add(x,y,hard)
        for g,(labels,_) in enumerate(self.groups):
            fee = self.cost[g]
            if g in selected:
                forced+=fee
                continue
            for side in {v[0] for v in labels}:
                block=("page",g,side)
                share = fee if g not in self.mixed else (fee+side)//2
                charge = hard if g in rejected else share
                if side:
                    graph.add(block,"sink",charge)
                else:
                    graph.add("source",block,charge)
            for v in labels:
                block=("page",g,v[0])
                if v[0]:
                    graph.add(v,block,hard)
                else:
                    graph.add(block,v,hard)
        value,source=graph.solve()
        if value>=hard:
            return None
        depth=[[sum(((d,i,k) in source)==bool(d) for k in range(1,h+1))
                for i,h in enumerate(roots)] for d,roots in enumerate(self.limits)]
        gap=[g for g in self.mixed-selected-rejected if
             (("page",g,0) in source)==(("page",g,1) in source)]
        return value+forced,depth,gap

    def optimum(self,prices):
        full=sum(sum(map(sum,side)) for side in prices)
        hard = 1+full+sum(self.cost)+self.archive.cost(self.forced)
        best = dict(total=hard)
        visits = 0
        def branch(selected,rejected):
            nonlocal visits
            visits+=1
            outcome = self.relax(prices,hard,selected,rejected)
            if outcome is None:
                return
            lower,depth,gaps=outcome
            if lower>=best["total"]:
                return
            physical,work=self.bill(depth,prices)
            if physical+work<best["total"]:
                best.update(total=physical+work,physical=physical,work=work,depth=depth)
            if lower<best["total"]:
                require(gaps,"unexplained cut gap")
                g=max(gaps,key=lambda k:(self.cost[k],k))
                branch(selected|{g},rejected)
                branch(selected,rejected|{g})
        branch(set(),set())
        require(best["total"]<hard,"no feasible combined prefix")
        best.update(visited=visits,groups=len(self.groups),mixed=len(self.mixed),
                    mixed_pages=sum(self.groups[g][1].bit_count() for g in self.mixed))
        return best


def prices(layers,weight,positions):
    return [[[weight*(len(layer) if positions else 1) for layer in root] for root in side]
            for side in layers]


# Work is a component of the comparison metric only. The numbers
# are sensitivity settings with no conversion to wall time.
RATES={"layer":(4096,False),"label":(8,True),"line":(64,True)}


class Actions:
    """Auxiliary vertices after every physical block in the shared cover."""
    def __init__(self,archive,fees):
        from types import SimpleNamespace
        self.fees=fees
        self.first=len(archive.tree)
        self.physical=(1<<self.first)-1
        self.tree=archive.tree+[SimpleNamespace(length=0) for _ in range(128)]
        self.offsets=archive.offsets+[(1<<64)-1-i for i in range(128)]

    def cost(self,mask):
        return sum(self.tree[i].length for i in bits(mask))

    def select(self,front,depth,offered,credits,pairs,row):
        from block_model import credit
        both=[{},{}]
        for d,side in enumerate(front):
            for i,mask in side.items():
                key=self.first+64*d+i
                self.tree[key].length=self.fees[d][i][depth[d][i]]
                both[d][i]=mask|(1<<key)
                offered|=1<<key
        chosen=credit(self,offered,credits,both,pairs,"choose",row,self.physical)
        stages=chosen>>self.first
        row.update(work=self.cost(chosen&~self.physical),residual=sum(credits.values()),
                   advance=[stages&((1<<64)-1),stages>>64])
        return chosen&self.physical


def forecast(source,leaves,cap,mode,trial,routes=None):
    from block_model import Archive,exact,schedule,strips
    packet,_,pairs,distance,layers,_=trial
    archive=Archive(leaves,packet["predicate"])
    required=archive.all_layers(layers)
    cut=Cut(archive,required,pairs,distance)
    oracle=exact(archive,*constraints(required,pairs,distance))
    pure=cut.optimum(prices(layers,0,False))
    require(oracle["optimum"]==pure["total"],"joint zero price")
    views=list(strips(source,packet["predicate"],packet["rows"],cap,mode))
    physical=dict(zip(bits(archive.leaves),views,strict=True))
    answer=[k for k,(i,j,_) in enumerate(pairs) if distance[i][j]]
    result=dict(oracle=oracle,pure=pure,accepted=answer,combined={})
    if routes is None:
        for method in ("cache","choose"):
            result[method]=schedule(archive,trial,required,physical,method,details=True)
    for tag,(weight,by_size) in RATES.items():
        fees=prices(layers,weight,by_size)
        result["combined"][tag]=cut.optimum(fees)
        if routes is None or tag=="label":
            result[tag]=schedule(archive,trial,required,physical,tag,Actions(archive,fees),True,routes)
    return result
