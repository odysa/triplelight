"""Check every fixed-price solution and aggregate each pre-existing choice without rerouting."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from aligned_groups import Counts, select
from alignment_study import NATIVE, PROTOCOL, at_budget, native, occurrences
from audit_pack import require, same, uint
from history_replay import FILE as HISTORY, SHA256 as PRIOR, read, replay as history
from prepare import digest


FILE = HISTORY.parent.parent / "vldb-packed-acquire/alignment.json.gz"
SHA256 = "0beb12630d3123263e8350f17da7d8c6bd1a08751ea6121545fe03d8938b86b9"
VECTORS = {0:0,2:1,3:1,4:2}


def validate(row):
    require(len(row)==13 and all(uint(x) for x in row),"invalid profile")
    q = Counts(*row[:6])
    q.validate()
    front,back = row[6:8]
    deck = row[8:]
    require(deck == sorted(deck,reverse=True) and deck[0]==deck[1]==q.scalar and deck[4]==q.total,
            "inconsistent reachable budgets")
    for allowance in range(q.total,q.scalar+1):
        winning = select(q,allowance)
        require(winning[1:] == at_budget(deck,allowance),"certificate disagrees with selection")
    for observed in (front,back):
        require(observed in VECTORS and deck[observed] == q.total, "unknown orientation")
    return q


def metrics(full,inside):
    u,e = validate(full),validate(inside)
    require(u.middle == e.middle and all(x>=y for x,y in zip(u,e,strict=True))
            and all(x>=y for x,y in zip(full[8:],inside[8:],strict=True)),
            "clipping increased the minimum price")
    front,back = full[6:8]
    forward = min(front,back)
    optimal = select(u,u.total).descriptors
    clipped = select(e,u.total).descriptors
    extra = select(u,u.total+1).descriptors
    require(clipped<=optimal<=forward and extra<=optimal, "inverted choice")
    return Counter(dict(openings=1,calls=u.total,scalar_calls=u.scalar,scalar_extra=u.scalar-u.total,
                        forward=front,reverse=back,cheaper_orientation=forward,optimal=optimal,
                        forward_vectors=VECTORS[front],optimal_vectors=VECTORS[optimal],
                        extra_descriptors=extra,clipped=clipped,
                        clipped_minimum=select(e,e.total).descriptors,
                        improves_forward=int(front>optimal),improves_both=int(forward>optimal),
                        aligned=int(optimal==0),mandatory=int(clipped>0),
                        ambiguous=int(not clipped and optimal>0),
                        clip_changes_optimum=int(clipped!=optimal),
                        clip_higher_at_minimum=int(select(e,e.total).descriptors>optimal),
                        incompatible=int(max(u.align_left,u.align_right)==u.total<u.scalar),
                        double_forced=int(min(u.align_left,u.align_right)>u.total),
                        always_scalar_extra=int(e.scalar>u.total)),**{f"cost_{optimal}":1})


def add(totals,amounts,mult):
    for col,n in amounts.items():
        totals[col] += n*mult


def replay(data):
    require(data["protocol"]==PROTOCOL and data["history"]==PRIOR==digest(HISTORY.read_bytes())
            and data["source"]==NATIVE and same(data["synthetic"],native()), "changed inputs")
    before = read(HISTORY)
    history(before)
    visits = occurrences(before)
    keys = sorted({k for k,g in visits})
    require(len(keys)==5684 and sum(visits.values())==54870,"incomplete census")
    stats = defaultdict(Counter)
    for _,cap,row in data["synthetic"]:
        result = metrics(row,row)
        add(stats["native"],result,1)
        add(stats[f"native_cap_{cap}"],result,1)
    for (record,full,inside),key in zip(data["rows"],keys,strict=True):
        require(same(record,key),"unexpected opening")
        order,h,i,width,fill,reuse = key
        require(fill==full[5] and reuse==full[0]+full[2], "unmatched exposure")
        result = metrics(full,inside)
        add(stats["unique"],result,1)
        for g in range(3):
            occurrences_of_arm = visits[key,g]
            if occurrences_of_arm:
                for label in ("all",f"gate_{g}",order,f"{order}_{g}","gated" if g else "matched",
                              f"window_{h}"):
                    add(stats[label],result,occurrences_of_arm)
    for result in stats.values():
        require(result["aligned"]+result["mandatory"]+result["ambiguous"]==result["openings"]
                and result["mandatory"]==result["always_scalar_extra"], "wrong partition")
    return dict(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path,nargs="?",default=FILE)
    path = parser.parse_args().archive
    require(digest(FILE.read_bytes())==SHA256,"changed proof")
    data=read(path)
    if path!=FILE:
        require(same(data,read(FILE)),"changed geometry")
    print(json.dumps(replay(data),indent=2,sort_keys=True))
