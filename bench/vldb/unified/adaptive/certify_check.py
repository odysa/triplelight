"""Predict exact ordered layer products and directory work directly from SPO."""
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
from dataclasses import dataclass
from functools import reduce
from itertools import product
from operator import and_,or_

from panel import require
import page_check
import reach_oracle
import screen_check

MODES=("neighbors","reject","occupied","cardinality","shared_output","siblings")
LIMIT=(1<<64)-1
COLUMNS=("examined","reconsidered","empty","certain","covered","skipped_subtree_bytes",
         "skipped_rows","regions","intervals","inputs","counts","counted","checked",
         "labels","implied","surplus","screen_metadata","screen_records","decoded")


def mark(digest,out):
    def push(x):
        nonlocal digest
        v=digest^x
        digest=(((v<<23)|(v>>41))*0x9e3779b97f4a7c15)&LIMIT
    push(len(out))
    for key in sorted(out):
        push(key)
        push(out[key])
    return digest


def schedule(trial):
    """Recreate the chosen layer depths solely from exact distances."""
    packet,_,pairs,distance,layers,graph=trial
    stops=[[len(sequence) for sequence in side] for side in layers]
    optimum=reach_oracle.optimum(stops,distance,pairs)
    depth=[[0]*len(side) for side in stops]
    reached=[{steps[0][0] for steps in side} for side in layers]
    exhausted=[0,0]
    rounds=[]
    digest=arrivals=0
    while True:
        selected=[]
        used=[set(),set()]
        for a,b,_ in pairs:
            if a in used[0] or b in used[1] or reach_oracle.decided(depth,stops,distance,a,b):
                continue
            selected.append([a,b])
            used[0].add(a)
            used[1].add(b)
        if not selected:
            break
        front=[defaultdict(int),defaultdict(int)]
        truth=[defaultdict(int),defaultdict(int)]
        inserted=[0,0]
        for side in range(2):
            for i in used[side]:
                steps=layers[side][i]
                for x in steps[depth[side][i]]:
                    front[side][x]|=1<<i
                depth[side][i]+=1
                if depth[side][i]==len(steps):
                    exhausted[side]|=1<<i
                else:
                    added=steps[depth[side][i]]
                    inserted[side]+=len(added)
                    reached[side].update(added)
            for x,lanes in front[side].items():
                for y in graph[side].get(x,()):
                    truth[side][y]|=lanes
            digest=mark(digest,truth[side])
            arrivals+=len(truth[side])
        record=dict(selected=selected,frontier=list(map(len,front)),
                    positions=[sum(x.bit_count() for x in f.values()) for f in front],
                    inserted=inserted,reached=list(map(len,reached)),exhausted=exhausted.copy())
        rounds.append((record,front,truth))
    purchased=sum(map(sum,depth))
    require(optimum["optimum"]<=purchased<=2*optimum["optimum"],"layer bound")
    accepted=[k for k,(a,b,_) in enumerate(pairs) if distance[a][b]]
    summary=dict(arrivals=arrivals,arrival_digest=digest,layers=purchased,rounds=len(rounds),
                 accepted=accepted,mass=packet["positive"])
    return rounds,summary,optimum


def intervals(node,layout,axis):
    """Explicit list of clipped buckets, including the omitted-axis case."""
    lo,hi=node.low[axis],node.high[axis]
    if axis not in screen_check.indexes(layout.tag):
        return [(lo,hi)]
    q=layout.shifts[axis]
    return [(max(lo,v<<q),min(hi,((v+1)<<q)-1)) for v in range(lo>>q,(hi>>q)+1)]


def products(node,name,p,side):
    """Decode occupied combinations as sets of per-target source intervals."""
    mask=node.choices[name]
    selected=screen_check.indexes(mask.tag)
    axes=[intervals(node,mask,i) for i in range(3)]
    x,y=2*side,2-2*side
    def possible(index):
        a,b=axes[1][index]
        return a<=p<=b
    if mask.tag<8:
        for j,a in enumerate(selected):
            axes[a]=[r for i,r in enumerate(axes[a]) if mask.bits>>(j*mask.bins+i)&1]
        if any(possible(i) for i in range(len(axes[1]))):
            yield axes[x],axes[y],node.low[y]==node.high[y]
    else:
        by_target=defaultdict(list)
        for coords in product(*(range(len(side)) for side in axes)):
            rank=sum(coords[i]*mask.bins**j for j,i in enumerate(selected))
            if mask.bits>>rank&1 and possible(coords[1]):
                by_target[coords[y]].append(axes[x][coords[x]])
        for target,xs in sorted(by_target.items()):
            yield xs,[axes[y][target]],True


def size(intervals):
    return sum(hi-lo+1 for lo,hi in intervals)


@dataclass
class Attempt:
    predicate:int
    name:str
    model:str
    leaves:dict
    cache:dict

    def regions(self,node,side):
        if (node,side) not in self.cache:
            shapes=list(products(node,self.name,self.predicate,side))
            missing=sum(size(x)*size(y) for x,y,_ in shapes)-node.rows
            if node.low[1]==node.high[1]:
                require(missing>=0,"invalid predicate capacity")
            self.cache[node,side]=shapes,missing
        return self.cache[node,side]



def visits(attempt,root,front,truth,bill,opened=None):
    """A fresh, uncompressed relation supplies each genuinely opened strip."""
    out=[defaultdict(int),defaultdict(int)]
    keys=list(map(sorted,front))
    reads=Counter(bytes=0,blocks=0,leaves=0)
    policy=attempt.model
    def active(node):
        if not node.low[1]<=attempt.predicate<=node.high[1]:
            return False
        return any(bisect_left(xs,node.low[i])<bisect_right(xs,node.high[i])
                   for i,xs in zip((0,2),keys,strict=True))

    def covered(side,lo,hi,bits):
        if hi-lo+1>len(out[side]):
            return False
        matched=0
        for y in range(lo,hi+1):
            if y in out[side]:
                bill["checked"]+=1
                if bits&~out[side][y]:
                    return False
                matched+=1
        return matched==hi-lo+1

    def needs(child,again=False):
        bill["reconsidered" if again else "examined"]+=1
        require(active(child),"noncandidate")
        exists=child.low[1]==child.high[1] and not again and policy!="reject"
        capacity=exists and policy!="occupied"
        share=policy in ("shared_output","siblings")
        required=imperfect=possible=False
        for side in range(2):
            if not front[side]:
                continue
            shapes,d=attempt.regions(child,side)
            count=capacity and d<len(keys[side])
            for source,target,each in shapes:
                bill["regions"]+=1
                hits=[]
                full=[]
                for lo,hi in source:
                    bill["intervals"]+=1
                    start=bisect_left(keys[side],lo)
                    stop=bisect_right(keys[side],hi)
                    block=[front[side][x] for x in keys[side][start:stop]]
                    bill["inputs"]+=len(block)
                    hits.extend(block)
                    full.append(reduce(and_,block) if len(block)==hi-lo+1 else 0)
                upper=reduce(or_,hits,0)
                if count:
                    bill["counted"]+=1
                    bill["counts"]+=sum(mask.bit_count() for mask in hits)
                if not upper:
                    continue
                possible=True
                guaranteed=reduce(or_ if each else and_,full)
                frequent=0
                if count:
                    for i in range(upper.bit_length()):
                        if sum((m>>i)&1 for m in hits)>d:
                            frequent|=1<<i
                for lo,hi in target:
                    singleton=guaranteed if exists and lo==hi else 0
                    forced=singleton|frequent
                    if forced:
                        require(hi-lo<child.rows,"impossible lower bound")
                        for y in range(lo,hi+1):
                            require(not (forced&~truth[side].get(y,0)),"spurious arrival")
                            out[side][y]|=forced
                            bill["labels"]+=1
                            bill["implied"]+=forced.bit_count()
                            bill["surplus"]+=(forced&~singleton).bit_count()
                    missing=upper&~forced
                    if missing:
                        imperfect=True
                        required|=not share or not covered(side,lo,hi,missing)
        if not required:
            bill["empty" if not possible else "certain" if not imperfect else "covered"]+=1
            bill["skipped_rows"]+=child.rows
            bill["skipped_subtree_bytes"]+=child.size
        return required

    def visit(node):
        reads["blocks"]+=1
        if not node.children:
            if opened is not None:
                opened.append(node.begin)
            reads["leaves"]+=1
            reads["bytes"]+=node.size
            bill["images"]+=node.size
            for x,y in attempt.leaves[node.begin]:
                for d,(source,target) in enumerate(((x,y),(y,x))):
                    if source in front[d]:
                        bill["decoded"]+=1
                        out[d][target]|=front[d][source]
            return
        cost=8+56*len(node.children)
        reads["bytes"]+=cost
        bill["directory"]+=cost
        if attempt.name!="plain":
            for child in node.children:
                if child.h>6:
                    continue
                duplicate,_=screen_check.room(child.low,child.high,child.h)
                bill["screen_records"]+=1
                bill["screen_metadata"]+=8+8*(duplicate<3)
        candidates=(c for c in node.children if active(c))
        if policy=="siblings":
            candidates=[c for c in candidates if needs(c)]
        for child in candidates:
            if policy=="neighbors" or needs(child,policy=="siblings"):
                visit(child)

    visit(root)
    require(out==truth,"incomplete upward proof")
    return dict(reads)


def compare(source,tree,cap,trial,name,modes=MODES,observe=None):
    p,n=trial[0]["predicate"],trial[0]["rows"]
    strips={}
    i=0
    with source.open("rb") as raw:
        for block in page_check.adaptive(raw,n,cap,"auto",Counter()):
            strips[i]=[(x,y) for x,q,y in block if p==q]
            i+=len(block)
    require(i==n,"leaf coverage")
    layers,identity,oracle=schedule(trial)
    cache={}
    predictions={}
    for mode in modes:
        attempt=Attempt(p,name,mode,strips,cache)
        bill=Counter(dict.fromkeys(COLUMNS,0))
        bill.update(directory=28,images=0)
        rounds=[]
        for record,front,truth in layers:
            opened=[] if observe else None
            charge=visits(attempt,tree.root,front,truth,bill,opened)
            if observe:
                observe(mode,record,front,opened)
            rounds.append(dict(record,**charge))
        bill["bytes"]=bill["directory"]+bill["images"]
        bill["seeks"]=1+sum(r["blocks"] for r in rounds)
        bill["leaves"]=sum(r["leaves"] for r in rounds)
        predictions[mode]=dict(summary=dict(bill,**identity),rounds=rounds)
    return dict(oracle=oracle,methods=predictions)
