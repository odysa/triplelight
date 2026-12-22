"""Rebuild occurrence columns and generated-rank sizes from raw edge sets."""
from collections import Counter
import struct

import axis_check
from panel import require


def choice(edges,ordinary,body=None):
    """Independently compare both event orders against the former grammar."""
    labels=[Counter(v) for v in zip(*edges)]
    columns=[axis_check.words(sorted(c)) for c in labels]
    before=sum(map(len,columns))+ordinary
    n=len(edges)
    step=(n+7)//8
    best=(before,None)
    for target,c in enumerate(labels):
        bits=(max(c)-min(c)).bit_length()
        if not bits:
            continue
        major=labels[1-target]
        irregular=int(len(set(major.values()))>1)
        size=8*((n*bits+63)//64) if body is None else body(edges,target,bits)
        candidate=len(columns[1-target])+13+size+step*irregular
        if candidate<best[0]:
            best=(candidate,target)
    return best,columns,labels


def column(ids,cyclic=False,expanded=False,linked=False):
    """The high header bit switches from sorted labels to all occurrences."""
    base=min(ids)
    width=(max(ids)-base).bit_length()
    literals=ids
    links=b""
    if linked:
        repeat=[i for i in range(len(ids)-1) if ids[i+1]==ids[i]]
        require(bool(repeat),"empty repetition mask")
        links=sum(1<<i for i in repeat).to_bytes((len(ids)+6)//8,"little")
        literals=[x for i,x in enumerate(ids) if not i or x!=ids[i-1]]
    packed=sum((x-base)<<(width*i) for i,x in enumerate(literals))
    tag=128+width if not cyclic else (128 if width==64 else 192+width)
    require(not (cyclic and expanded),"two occurrence markers")
    size=len(ids)|(int(expanded)<<31)|(int(linked)<<30)
    return struct.pack("<QIB",base,size,tag)+links+packed.to_bytes(8*((width*len(literals)+63)//64),"little")


def matrix(edges,labels,target):
    major=1-target
    marked=len(set(labels[major].values()))>1
    result=bytearray([12+major+2*marked])
    if marked:
        end=0
        marker=0
        for v in sorted(labels[major]):
            end+=labels[major][v]
            marker|=1<<(end-1)
        result.extend(marker.to_bytes((len(edges)+7)//8,"little"))
    return result


def inspect(raw,edges,ordinary,counts,usage,profiles=None,predicate=None,arrange=None,selector=None):
    """Check an entire direct part byte for byte against the source.

    A direct payload contains no rank planes. Recovering the fixed major
    runs and the raw opposite labels in that order specifies all edges.
    """
    (cost,target),columns,labels=(selector or choice)(edges,ordinary)
    if selector:
        selector.record(edges,ordinary,cost,target,counts)
    inline=selector if selector and selector.inline else None
    if target is None:
        if inline:
            inline.charge(usage,0)
        return None
    n=len(edges)
    links=0
    literals=n
    if arrange:
        part=arrange(predicate,edges,target,counts)
        linked=getattr(part,"linked",False)
        if inline and inline.ordinal:
            columns[target]=inline.column(part)
        else:
            columns[target]=column(part.events,part.cyclic,part.expanded,linked)
        if linked:
            links=(n+6)//8
            literals=1+sum(part.events[i]!=part.events[i-1] for i in range(1,n))
            adjustment=8*((n*part.width+63)//64)-links-8*((literals*part.width+63)//64)
            require(adjustment>0,"unprofitable repeat mask")
            if selector is None or not selector.repriced:
                cost-=adjustment
            usage["expanded_slots"]+=n
            usage["link_bytes"]+=links
        profiles.append(part)
    else:
        event=[pair[target] for pair in sorted(edges,key=lambda pair:(pair[1-target],pair[target]))]
        columns[target]=column(event)
    matrix_bytes=matrix(edges,labels,target)
    expected=b"".join(columns)+matrix_bytes
    require(cost+1==len(expected) and raw[:len(expected)]==expected,"occurrence column, marker, or price")
    rank_count=len(labels[target])
    if profiles is not None and arrange is None:
        import natural_check
        profiles.append(natural_check.profile(predicate,edges,target))
    usage["parts"]+=1
    usage["slots"]+=n
    usage["representatives"]+=rank_count
    usage["rank_planes"]+=((n+7)//8)*(rank_count-1).bit_length()
    usage["generated_literals"]+=literals
    if inline:
        inline.charge(usage,literals)
    ordinal=bool(inline and inline.ordinal)
    usage["scratch"]=max(usage["scratch"],n if ordinal else n+literals)
    counts["carrier_s" if target==0 else "carrier_o"]+=n
    counts["event_bytes"]+=part.words if ordinal else len(columns[target])-13-links
    counts["parts"]+=1
    counts["planes"]+=n
    counts["gaps"]+=sum(map(len,columns))-26-links
    counts["body"]+=len(matrix_bytes)-1
    return len(expected)


def accumulate(counts,usage):
    for key in ("parts","slots","representatives","rank_planes","generated_literals","expanded_slots","link_bytes"):
        name="generated_"+key if key in ("parts","slots") else key
        counts[name]+=usage[key]
    peak=usage["representatives"]+usage["rank_planes"]+usage["link_bytes"]+usage["scratch"]
    for key in ("private_fields","private_bytes","private_ids","private_literals","private_keys","ordinal_reads"):
        if usage[key]:
            counts[key]+=usage[key]
    peak+=8*usage["private_ids"]-usage["private_keys"]
    counts["peak_rank_bytes"]=max(counts["peak_rank_bytes"],peak)


def verify(event,actual=None):
    fields=("generated_parts","generated_slots","representatives","rank_planes","peak_rank_bytes")
    if "generated_literals" in event:
        fields+=("generated_literals","expanded_slots","link_bytes")
    if actual is not None:
        require(all(event[key]==actual[key] for key in fields),"generated navigation charge")
    if actual is not None:
        for key in ("private_fields","private_bytes","private_ids","private_literals","private_keys"):
            require(event.get(key,0)==actual.get(key,0),"inline accounting "+key)
    n=event["generated_slots"]
    d=event["representatives"]
    moved=event.get("reorder_slots",0)
    reads=event.get("reorder_reads",0)
    require(0<=moved<=2*n and moved<=reads<=2*n+moved and bool(reads)==bool(moved),"rank restoration")
    c=event.get("generated_literals",n)
    extra=event.get("expanded_slots",0)
    links=event.get("link_bytes",0)
    require(0<=n-c<=extra<=n and bool(links)==bool(extra)==bool(n-c),"expanded ownership")
    literal=event.get("private_literals",0)
    keys=event.get("private_keys",0)
    ids=event.get("private_ids",0)
    require(0<=keys<=min(ids,d) and keys<=literal<=c,"inline alphabet counts")
    rank_reads=(5+8*((literal+63)//64)) if literal else 0
    if actual is not None:
        rank_reads=actual.get("ordinal_reads",0)
    floor=9*(c-literal)+reads+(extra-(n-c))+2*links+rank_reads
    require(n>=c>=d>=event["generated_parts"] and event["rank_reads"]>=floor,"sorted ID positions")
    if c==literal and actual is not None:
        require(event["rank_reads"]==floor,"ordinal read charge")
    require(event["sorted"]>=c-literal and event["buffered"]>=n+2*(c-literal)+extra+d-keys+moved+ids,
            "transient rank work")
    if not n:
        peak=event["peak_rank_bytes"]
        require(bool(peak)==bool(ids) and peak<=8*ids,"unexplained sorted support memory")
        require(not any(event[k] for k in (*fields,"rank_reads") if k!="peak_rank_bytes"),
                "unexplained synthesis")


def compare(trial,base,file=""):
    require(trial[file+"bytes"]<=base[file+"bytes"] and trial[file+"seeks"]==base[file+"seeks"],
            "added physical traffic")
    n=trial["generated_slots"]
    c=trial.get("generated_literals",n)
    extra=trial.get("expanded_slots",0)
    c-=trial.get("private_literals",0)
    d=trial["representatives"]-trial.get("private_keys",0)+trial.get("private_ids",0)
    require(trial["sorted"]==base["sorted"]+c,"unexplained ordering")
    require(trial["buffered"]==base["buffered"]+n+2*c+extra+d+trial.get("reorder_slots",0),
            "unexplained buffering")
