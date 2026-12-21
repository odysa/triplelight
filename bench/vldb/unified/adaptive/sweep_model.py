"""Strip-by-strip bounds and independent sequential field prices."""
from collections import Counter

import page_check
import planes_model
from panel import require
from signature_model import clip


def minimum(tasks,entry):
    lower = 0
    for xs,ys in tasks:
        rows = clip(xs,entry.low[0],entry.high[0])
        cols = clip(ys,entry.low[2],entry.high[2])
        if rows and cols:
            lower += 22*(1+len(rows))
            if {entry.low[0],entry.high[0]}.intersection(rows):
                lower += 22*len(cols)
    return lower


def forecast(source,queries,n,cap,mode,leaves):
    rows,columns,tasks = planes_model.registry(source,queries)
    common = Counter(considered=0,qualified=0,cap=0,floor=0)
    cost = Counter(terminals=0,planes=0,budget=0,route_writes=0,measured=0)
    with source.open("rb") as data:
        subsets = page_check.adaptive(data,n,cap,mode,Counter())
        for values,(_,entry) in zip(subsets,leaves,strict=True):
            q = entry.low[1]
            if n<=cap or q!=entry.high[1]:
                continue
            lower = minimum(tasks[q],entry)
            if not lower:
                continue
            common.update(considered=1)
            if lower<entry.length:
                continue
            common.update(qualified=1,cap=entry.length,floor=lower)
            edges = [(x,y) for x,_,y in values]
            actual = planes_model.scan(edges,rows[q],columns[q],Counter(),cost)
            require(actual<=entry.length,"strip cost")
            cost.update(measured=actual)
    return dict(many_proof=common,many_admit={**common,
                **{k:cost[k] for k in ("terminals","planes","budget","route_writes","measured")}})


def compare(plans):
    direct,swept,proof,admitted = (r["events"][0] for r in plans)
    require(direct["local_read_bytes"]==proof["local_read_bytes"],"direct baseline")
    require(direct["bytes"]==swept["bytes"]==proof["bytes"]==admitted["bytes"],"file cover")
    require(proof["measured"]>=admitted["floor"]>=admitted["cap"]>=admitted["measured"],
            "certificate")
    saved = proof["measured"]-admitted["measured"]
    require(direct["local_read_bytes"]-admitted["local_read_bytes"]==saved,"savings")
