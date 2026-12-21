"""Rebuild occurrence columns and generated-rank sizes from raw edge sets."""
from collections import Counter
import struct

import axis_check
from panel import require


def choice(edges,ordinary):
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
        candidate=len(columns[1-target])+13+8*((n*bits+63)//64)+step*irregular
        if candidate<best[0]:
            best=(candidate,target)
    return best,columns,labels


def column(ids,cyclic=False,expanded=False):
    """The high header bit switches from sorted labels to all occurrences."""
    base=min(ids)
    width=(max(ids)-base).bit_length()
    packed=sum((x-base)<<(width*i) for i,x in enumerate(ids))
    tag=128+width if not cyclic else (128 if width==64 else 192+width)
    require(not (cyclic and expanded),"two occurrence markers")
    size=len(ids)|(int(expanded)<<31)
    return struct.pack("<QIB",base,size,tag)+packed.to_bytes(8*((width*len(ids)+63)//64),"little")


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


def inspect(raw,edges,ordinary,counts,usage,profiles=None,predicate=None,arrange=None):
    """Check an entire direct part byte for byte against the source.

    A direct payload contains no rank planes. Recovering the fixed major
    runs and the raw opposite labels in that order specifies all edges.
    """
    (cost,target),columns,labels=choice(edges,ordinary)
    if target is None:
        return None
    n=len(edges)
    if arrange:
        part=arrange(predicate,edges,target,counts)
        columns[target]=column(part.events,part.cyclic,part.expanded)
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
    usage["scratch"]=max(usage["scratch"],2*n)
    counts["carrier_s" if target==0 else "carrier_o"]+=n
    counts["event_bytes"]+=len(columns[target])-13
    counts["parts"]+=1
    counts["planes"]+=n
    counts["gaps"]+=sum(map(len,columns))-26
    counts["body"]+=len(matrix_bytes)-1
    return len(expected)


def accumulate(counts,usage):
    for key in ("parts","slots","representatives","rank_planes"):
        name="generated_"+key if key in ("parts","slots") else key
        counts[name]+=usage[key]
    peak=usage["representatives"]+usage["rank_planes"]+usage["scratch"]
    counts["peak_rank_bytes"]=max(counts["peak_rank_bytes"],peak)


def verify(event,actual=None):
    fields=("generated_parts","generated_slots","representatives","rank_planes","peak_rank_bytes")
    if actual is not None:
        require(all(event[key]==actual[key] for key in fields),"generated navigation charge")
    n=event["generated_slots"]
    d=event["representatives"]
    moved=event.get("reorder_slots",0)
    reads=event.get("reorder_reads",0)
    require(0<=moved<=2*n and moved<=reads<=2*n+moved and bool(reads)==bool(moved),"rank restoration")
    require(n>=d>=event["generated_parts"] and event["rank_reads"]>=9*n+reads,"sorted ID positions")
    require(event["sorted"]>=n and event["buffered"]>=3*n+d+moved,"transient rank work")
    if not n:
        require(not any(event[k] for k in (*fields,"rank_reads")),"unexplained synthesis")


def compare(trial,base,file=""):
    require(trial[file+"bytes"]<=base[file+"bytes"] and trial[file+"seeks"]==base[file+"seeks"],
            "added physical traffic")
    n=trial["generated_slots"]
    require(trial["sorted"]==base["sorted"]+n,"unexplained ordering")
    require(trial["buffered"]==base["buffered"]+3*n+trial["representatives"]+trial.get("reorder_slots",0),
            "unexplained buffering")
