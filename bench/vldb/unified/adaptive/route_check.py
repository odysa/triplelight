"""Independently certify clipped runs and physical skips from raw adjacency lists."""
from bisect import bisect_left, bisect_right
from itertools import pairwise
import struct

import natural_check
from panel import require

MODES=("rotated","minimum")
FIELDS=("peers","natural","splits","jumps","followed","jump_reads","span","steps",
        "table_reads","table_entries","setup_reads","peak_table_bytes")


def endpoint_fixture(shape):
    """Disjoint endpoint witnesses plus nonmonotone singleton lists.
    At K=128 each independent block occupies exactly one part.
    """
    three=((2,),(0,1,2),(0,))
    four=((1,),(0,1,2,3),(2,))
    if shape=="three":
        gadgets=(three,)*8
    elif shape=="four":
        gadgets=(four,)*8
    else:
        gadgets=(three,four)*4
    out=[]
    base=0
    for pattern in gadgets:
        out.extend(tuple(base+x for x in row) for row in pattern)
        base+=len(pattern[1])
    left=128-sum(map(len,out))
    out.extend((base+67*x%left,) for x in range(left))
    return tuple(out)


# Same edge order and repeat opportunities. Only the numerical
# spacing of subject IDs changes in the compact companion.
_CLUSTERED=tuple(((x//2 if x<32 else 16+67*(x-32)%96),) for x in range(128))

def packet(n,d):
    """The last rank supplies the same high endpoint for every strip."""
    return tuple((37*j%d,) for j in range(d) for _ in range(1+int(j<n-d)))


def edge_case(slack):
    """Force a maximal lost equality at the last nontrivial list."""
    flips=slack+1
    tail=(-3*slack-5)%32
    rows=[(3,)]*(249-3*flips-4-tail)
    for j in range(flips+1):
        value=3-j%2
        rows.extend(((value,),(j%2,value)))
    rows.append((value,))
    rows.extend((j%2,) for j in range(tail))
    return tuple(rows)


def selected_pair(name,i,v):
    if name=="excess":
        return i,((1<<63)+255 if v==255 else v)
    if name=="windfall":
        return i,(1<<62 if v==32 else v)
    if name=="rebid":
        return (2048 if i==127 else i),257*v
    n,d=(129,116) if name=="boundary" else (249,218)
    return (2047 if i==n-1 else i),(1024+v if v==d-1 else v)


PATTERNS={
    "rebid":packet(128,104),
    "boundary":packet(129,116),
    "interleave":packet(129,116),
    "admission":packet(249,218),
    "slack":edge_case(0),
    "excess":tuple(((2*i+i//128+1)%256,) for i in range(256)),
    "windfall":tuple((19*j%33,) for j in range(53) for _ in range(4+int(j<37))),
    "rounded":((2,),(0,1,2),(0,),*((3+(i*7)%25,) for i in range(25))),
    "runslots":_CLUSTERED,
    "compactids":_CLUSTERED,
    "threepiece":endpoint_fixture("three"),
    "fourpiece":endpoint_fixture("four"),
    "pieces":endpoint_fixture("both"),
    "transposed":endpoint_fixture("both"),
    # The two four-edge gadgets have equal degrees and alphabets.
    "split":((2,),(0,3),(1,)),
    "idle":((1,),(0,2),(3,)),
    # Neither of the two interior peers repairs the whole chain alone.
    "chain":((4,),(2,5),(0,3),(1,),(6,),(7,)),
    # The cheapest single repair overlaps both members of the optimal pair.
    "exchange":((6,),(3,10),(0,8),(1,9),(5,11),(2,7),(4,),(12,),(13,),(14,),(15,)),
    # Only the first start can survive a chain of 63 interior lists.
    "linked":((126,),*((126-2*i,129-2*i) for i in range(1,64)),(1,)),
}


def write(out,name):
    pattern=PATTERNS[name]
    width=sum(map(len,pattern))
    if name in ("boundary","admission","rebid","windfall","excess","interleave"):
        # Distinct predicates keep a pair of overlapping O domains in
        # separate strips. The one-predicate control lets POS mix them.
        isolates=name not in ("interleave","rebid")
        blocks=2 if isolates else 256
        stride=4096 if name=="rebid" else 2048
        for block in range(blocks):
            for i,(v,) in enumerate(pattern):
                s,o=selected_pair("boundary" if name=="interleave" else name,i,v)
                key=o+65536*block if name=="rebid" else o
                out.write(struct.pack("<3Q",stride*block+s,13+block*isolates,key))
        return
    if name=="slack":
        for block in range(128):
            for i,row in enumerate(edge_case(block%32)):
                for v in row:
                    out.write(struct.pack("<3Q",block*256+i,13,v+block*4))
        return
    if name in ("rounded","runslots","compactids"):
        shift=0 if name=="compactids" else 40
        for block in range(32768//width):
            for i,row in enumerate(pattern):
                for j in row:
                    out.write(struct.pack("<3Q",((block*len(pattern)+i)<<shift),13,(block*width+j)*257))
        return
    if name in ("threepiece","fourpiece","pieces","transposed"):
        for block in range(32768//width):
            pairs=[((block*len(pattern)+i)*65537,(block*width+j)*257)
                   for i,row in enumerate(pattern) for j in row]
            if name=="transposed":
                pairs=sorted((y,x) for x,y in pairs)
            for s,o in pairs:
                out.write(struct.pack("<3Q",s,13,o))
        return
    for block in range(32768//width):
        for i,values in enumerate(pattern):
            for j in values:
                out.write(struct.pack("<3Q",block*len(pattern)+i,13,(width*block+j)*65537))


def rotations(values):
    """Left-to-right greedy rotation under the current minimum last value."""
    threshold=0
    cuts=[]
    for group in values:
        pivot=bisect_left(group,threshold)%len(group)
        cuts.append(pivot)
        threshold=group[pivot-1]
    return cuts


def options(values):
    """Search forward independently from every feasible starting boundary.
    A longer interval with the same start cannot improve the score.
    """
    edges={}
    for i,left in enumerate(values):
        threshold=left[-1]
        cuts=[]
        for j in range(i+1,len(values)):
            right=values[j]
            if values[j-1][-1]<=right[0]:
                break
            pivot=bisect_left(right,threshold)
            if pivot==len(right):
                break
            if not pivot:
                require(cuts,"empty repair")
                edges[i]=(j,cuts)
                break
            cuts.append(pivot)
            threshold=right[pivot-1]
    return edges


def optimum(values,arcs):
    """Forward DP with explicit paths. Maximize repairs, then minimize
    jumps, then prefer the latest list of starts among ties.
    """
    scores=[(0,0,()) for _ in values]
    for i in range(len(values)-1):
        scores[i+1]=max(scores[i+1],scores[i])
        if i in arcs:
            j=arcs[i][0]
            saved,budget,starts=scores[i]
            scores[j]=max(scores[j],(saved+1,budget+i-j,starts+(i,)))
    cuts=[0]*len(values)
    for i in scores[-1][2]:
        j,chain=arcs[i]
        cuts[i+1:j]=chain
    return cuts


def runs(groups,cuts):
    """Position triples contain selected ordinal, physical slot and ID."""
    result=[]
    for group,k in zip(groups,cuts,strict=True):
        for row in group[k:]+group[:k]:
            if not result or row[2]<result[-1][-1][2]:
                result.append([])
            result[-1].append(row)
    return result


def hops(chains):
    return sum(a[0]+1!=b[0] for run in chains for a,b in pairwise(run))


def capacity(n):
    return max(4,1<<(n-1).bit_length())


def tables(groups,values,arcs,width,n,chains,jumps,natural):
    """Price the Rust sweep by crossing counts, without building its
    successor/pivot arrays. Right lists stop at the first value at
    least as large as the preceding maximum.
    """
    size=len(values)
    cost=extra=0
    for i,(left,right) in enumerate(pairwise(values)):
        stop=min(len(right),bisect_left(right,left[-1])+1)
        cost+=sum(price(index,width) for _,index,_ in groups[i])
        cost+=sum(price(index,width) for _,index,_ in groups[i+1][:stop])
        if i+2<size and right[-1]>values[i+2][0]:
            extra+=bisect_right(left,right[-1])-bisect_right(left,right[0])
    cost+=sum(price(run[0][1],width) for run in chains)
    table=10*(size-1)+extra+3*len(arcs)+4*size+size-1-jumps+natural-len(chains)
    scratch=3*capacity(size)+2*n+3*size
    return table,cost,scratch


def price(slot,width):
    return 9+8*int(slot*width%64+width>64)


def token_price(values,n,natural,r,cuts):
    """Calculate retained starts by projecting all prior thresholds at
    once. Equal projected thresholds only need the latest token. The
    final value of a list remains in a register outside this set.
    """
    maximum=[0,0]
    tokens={}
    probes=pushes=0
    has_link=False
    number=0
    for i,row in enumerate(values):
        next_tokens={}
        if i and values[i-1][-1]>row[0]:
            boundary=values[i-1][-1]
            number+=1
            probes+=min(len(tokens),1+sum(x<=row[-1] for x in tokens))
            for x,start in (*tokens.items(),(boundary,number-1)):
                pivot=bisect_left(row,x)
                if 0<pivot<len(row):
                    key=row[pivot-1]
                    next_tokens[key]=max(next_tokens.get(key,-1),start)
            has_link|=any(number>start+1 for start in next_tokens.values())
        tokens=next_tokens
        pushes+=len(tokens)
        maximum[i%2]=max(maximum[i%2],len(tokens))
        require((len(tokens)+1)*(len(tokens)+2)<=2*n,"impossible frontier width")
    require(number+1==natural,"token boundaries")
    saved=natural-r
    splits=sum(bool(k) for k in cuts)
    reads=12*probes
    if saved:
        reads+=2*(natural-1-splits)+(splits-saved)+18*natural
    entries=pushes+n*(int(has_link)+int(bool(saved)))+saved
    memory=n*(int(has_link)+2*int(bool(saved)))+16*sum(capacity(v) for v in maximum if v)
    return reads,entries,memory

def account(bill,part,edges,selected,mode):
    side=part.carrier//2
    physical=sorted(edges,key=lambda e:(e[1-side],e[side]))
    chosen=None if selected is None else {i for chain in selected[0] for _,i in chain}
    bill["parts"]+=1
    bill["slots"]+=part.n
    bill["runs"]+=part.runs
    bill["packed_reads"]+=13+part.words
    groups=[]
    peer=None
    count=0
    for i,edge in enumerate(physical):
        if chosen is not None and i not in chosen:
            continue
        if peer!=edge[1-side]:
            groups.append([])
            peer=edge[1-side]
        groups[-1].append((count,i,edge[side]))
        count+=1
    if count==0:
        return
    values=[[x for _,_,x in group] for group in groups]
    width=(max(e[side] for e in edges)-min(e[side] for e in edges)).bit_length()
    m=len(groups)
    natural=1+sum(a[-1]>b[0] for a,b in pairwise(values))
    if mode=="rotated":
        cuts=rotations(values)
    else:
        arcs=options(values)
        cuts=optimum(values,arcs)
    chains=runs(groups,cuts)
    r=len(chains)
    jumps=hops(chains)
    require(r<=natural<=2*r-1 and jumps<=2*r,"rotation bound")
    if mode in ("minimum","forward"):
        require(jumps==sum(bool(a or b) for a,b in pairwise(cuts)),"unprofitable cut")
        if mode=="minimum":
            table,setup,peak=tables(groups,values,arcs,width,part.n,chains,jumps,natural)
            entries=2*m+2*part.n
        else:
            table,entries,peak=token_price(values,part.n,natural,r,cuts)
            setup=0
            old,extra,_=tables(groups,values,arcs,width,part.n,chains,jumps,natural)
            require(table<old+extra and table<=20*count,"logical planning bound")
        bill["table_entries"]+=entries
        bill["table_reads"]+=table
        bill["setup_reads"]+=setup
        bill["peak_table_bytes"]=max(bill["peak_table_bytes"],peak)
        bill["packed_reads"]+=setup
        bill["cache_reads"]+=table
        bill["held"]+=entries
    bill["peers"]+=m
    bill["natural"]+=natural
    bill["splits"]+=sum(bool(c) for c in cuts)
    bill["jumps"]+=jumps
    bill["followed"]+=jumps
    spans=sum(chain[-1][1]+1-chain[0][1] for chain in chains)
    require(count<=spans<=2*part.n,"physical interval overlap")
    bill["span"]+=spans
    bill["steps"]+=spans-r
    lookups=4*(count-r) if jumps else 0
    bill["jump_reads"]+=lookups
    bill["chosen"]+=count
    bill["intervals"]+=r
    bill["trees"]+=1
    bill["reverse"]+=count
    bill["refills"]+=count-r
    updates,duels=natural_check.tournament([[x for _,_,x in g] for g in chains])
    bill["comparisons"]+=duels
    bill["updates"]+=updates
    bill["packed_reads"]+=sum(price(i,width) for g in chains for _,i,_ in g[1:])
    bill["cache_reads"]+=11*count+spans-r+lookups+4*updates+16*duels
    bill["ordered"]+=count*int(r>1)
    bill["held"]+=count+2*r-1
    bill["cursor_bytes"]+=16*capacity(natural if mode=="forward" else r)+4*r+(part.n+3)//4


def combine(total,bill):
    maximum=max(total["peak_table_bytes"],bill["peak_table_bytes"])
    total.update(bill)
    total["peak_table_bytes"]=maximum
    total["peak_cursor_bytes"]=max(total["peak_cursor_bytes"],bill["cursor_bytes"])


def reconcile(record):
    for task in ("scan","peek"):
        old=record[task]
        rotated=record["rotated"][task]
        minimum=record["minimum"][task]
        require(rotated["intervals"]==minimum["intervals"]<=old["intervals"],"nonminimal runs")
        require(minimum["jumps"]<=rotated["jumps"],"unnecessary jumps")
        for trial in (rotated,minimum):
            for key in ("slots","chosen","runs","native","reverse","after_decoded"):
                require(old[key]==trial[key],"changed event set "+key)
        if "forward" in record:
            single=record["forward"][task]
            require(single["setup_reads"]==0,"reread packed values")
            for key in ("slots","chosen","runs","intervals","trees","native","reverse","refills",
                        "comparisons","updates","peers","natural","splits","jumps","followed",
                        "jump_reads","span","steps","after_decoded","after_sorted"):
                require(single[key]==minimum[key],"different chosen path "+key)
            require(single["packed_reads"]+minimum["setup_reads"]==minimum["packed_reads"],
                    "hidden packed probes")
            require(single["after_buffered"]-single["table_entries"]==
                    minimum["after_buffered"]-minimum["table_entries"],"hidden planning buffers")
            require(single["after_local_read_bytes"]-single["table_reads"]==
                    minimum["after_local_read_bytes"]-minimum["table_reads"]-minimum["setup_reads"],
                    "unexplained logical traffic")


def compare(records,control,variants):
    """Count paired differences for requests, before aggregating layouts."""
    from collections import Counter

    base={}
    results={(task,v):Counter() for v in variants for task in ("scan","peek")}
    for row in records:
        task,_,mode=row.get("task","").partition("_")
        if task not in ("scan","peek"):
            continue
        if mode==control:
            base[task]=row
            continue
        if mode not in variants:
            continue
        prior=base[task]
        require(all(row[k]==prior[k] for k in ("case","k","layout","order")),"alignment")
        out=results[task,mode]
        for x,y in zip(row["events"],prior["events"],strict=True):
            require(all(x.get(k)==y.get(k) for k in ("kind","sample","order","hash","rows")),"different request")
            out["calls"]+=1
            out["active"]+=int(x["walk_natural"]>0)
            out["less"]+=int(x["local_read_bytes"]<y["local_read_bytes"])
            out["more"]+=int(x["local_read_bytes"]>y["local_read_bytes"])
            out["intervals"]+=int(x["walk_intervals"]<y["walk_intervals"])
            out["cursor_growth"]+=int(x["walk_peak_cursor_bytes"]>y["walk_peak_cursor_bytes"])
            out["table_growth"]+=int(x["walk_peak_table_bytes"]>y.get("walk_peak_table_bytes",0))
    return results
