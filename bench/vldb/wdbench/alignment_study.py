"""Bind the alignment theorem to pre-existing openings and immutable paid-history geometry."""
import argparse
from bisect import bisect_left
from collections import Counter
from itertools import accumulate
from pathlib import Path
import sys

from aligned_groups import counts, invoice, organize, partition, select
from alignment_check import reach, verify
from audit_pack import require
from causal import Step
from history_replay import FILE, SHA256, read, replay
from history_study import Funded, WINDOWS
from paired_geometry import capture, sparse
from paired_scope import pinned
from placement_study import instances
from prepare import digest
from source_cache import emit
from source_fences import MASK_HEADER

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"packed_study"))
from acquire_model import CASES, fixture
from acquire_release import ARCHIVE, load, summarize


PROTOCOL = "7e7ec4c80ce33e37bd1f3762e2e0c7800163644e"
NATIVE = "f82cf25646bf80ba20dd0ad7973a2d5018ce14db72c3600f963175d58686db32"


def at_budget(reachability, budget):
    return next((cost,d) for d,cost in enumerate(reachability) if cost<=budget)


def certify(axis, window, cap, budget=None):
    q = counts(axis,window,cap)
    require(q == counts(axis,window,cap,True),"scalar count mismatch")
    bounds = reach(axis,window,cap)
    n = q.total
    require(n == bounds[4], "call optimum mismatch")
    if budget is None:
        budget = n
    for granted in sorted({n,n+1,budget,budget+1}):
        chosen = select(q,granted)
        executed = verify(axis,window,cap,organize(axis,window,cap,chosen.align))
        require(executed == tuple(chosen[1:]) == at_budget(bounds,granted),
                "realignment failed")
    endpoints = window[0],window[-1]
    front = invoice(partition(axis,endpoints,cap),window)
    back = invoice(partition(axis,endpoints,cap,True),window)
    require(front[0] == n == back[0],"wrong greedy price")
    return [*q,front[1],back[1],*bounds]


def native():
    require(digest(ARCHIVE.read_bytes()) == NATIVE,"changed V5 receipt")
    payload = load(ARCHIVE)
    summarize(payload)
    offsets = list(accumulate(fixture()["lengths"],initial=0))
    result = []
    for row in payload["rows"]:
        if row["phase"] != 0 or row["arm"] != "vector":
            continue
        (i,j),(a,b) = CASES[row["case"]]
        anchor = certify(offsets,(i,a,b,j),row["cap"])
        require(anchor[5] == row["groups"] and anchor[6] == row["descriptors"],
                "native baseline drift")
        result.append([row["case"],row["cap"],anchor])
    require(len(result) == 48,"incomplete matrix")
    return result


def occurrences(data):
    by_quote = Counter()
    for order, group in data["results"].items():
        for h,cell in zip(WINDOWS,group["panels"],strict=True):
            for g,labels in enumerate(cell["traces"]):
                for label in labels:
                    for i,line in enumerate(data["catalogue"][label]):
                        if line[0] == "fill":
                            x = Step(*line)
                            require(x.offer == x.copied == x.held-MASK_HEADER, "wrong payload")
                            by_quote[(order,h,i,x.offer,x.fill,x.reuse),g] += 1
    return by_quote


def resolve(axis, request, h, size, fill, reuse):
    """Recover the prior edge choice, preserving ties toward an earlier start."""
    debit = 8*(h+1)
    charge = MASK_HEADER+size
    quote = Funded(axis,request,debit,True)
    require(quote.price(charge) == fill, "incorrect opening count")
    candidates = []
    for w,span in quote.spans(size,False):
        if w != size:
            break
        if quote.price(charge,span) == reuse:
            candidates.append(span)
    require(candidates,"missing paid interval")
    a,b = min(candidates)
    # Resolve equal widths independently by physical endpoint equations.
    start,stop = request.core
    right = bisect_left(axis,axis[start]+size,start+1,stop+1)
    left = bisect_left(axis,axis[stop]-size,start,stop)
    cap = request.hit(charge+debit,False,True).cap
    first,last = request.plan.outer
    options = []
    for l,r in ((start,right),(left,stop)):
        if l<r<=stop and axis[r]-axis[l] == size:
            prices = counts(axis,(first,l,r,last),cap,True)
            if prices.left+prices.right == reuse:
                options.append((l,r))
    require(options and min(options) == (a,b),"wrong tie")
    return (first,a,b,last),(start,a,b,stop),cap


def study(pool,axis,table,proof,terms,traces):
    require(digest(FILE.read_bytes()) == SHA256, "changed history transfer")
    data = read(FILE)
    replay(data)
    visits = occurrences(data)
    schedule = instances(pool,axis,table,proof,terms,traces)
    keys = sorted({key for key,g in visits})
    require(len(keys) == 5684 and sum(visits.values()) == 54870, "unexpected admission count")
    records = []
    for key in keys:
        order,h,i,width,fill,reuse = key
        upper,core,cap = resolve(axis,schedule[order][i],h,width,fill,reuse)
        u = certify(axis,upper,cap)
        e = u if upper==core else certify(axis,core,cap,fill)
        require(u[5] == fill, "changed budget")
        records.append([key,u,e])
    return dict(protocol=PROTOCOL,history=SHA256,source=NATIVE,rows=records,synthetic=native())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("store",type=Path)
    parser.add_argument("archive",type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    axes,tables,proof = capture(corpus,args.store)
    terms,traces = sparse(args.store,tables,proof,0)
    emit(study(corpus,axes[0],tables[0],proof,terms,traces[0][0]), args.archive)
