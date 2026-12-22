"""A100. Check both slab coordinates against uncompressed sorted rank positions."""

import argparse
from bisect import bisect_left
from collections import defaultdict
import json
from pathlib import Path

import census_check as a99
from evidence import RESULTS, require
from handoff_check import images
import monotone_check as prior
import packed_check as a98
from packed_cost import exact, grant, posting
from split_check import CAP, SPLIT

PIN = "2a1a953b507e411a8f1e6695aa41422f64c2e503"
ARCHIVE = RESULTS / "slab-a100"
SLAB = dict(TL_SUCCINCT_MONOTONE_DIRECTORY="slab")
POLICIES = dict(slab=SLAB | a98.PACKED, joint=SLAB | a99.LEAVES | SPLIT)


def slab_exact(s,groups):
    totals = exact(s,groups)
    samples = 0
    for g in groups:
        low = posting(s,g)[0]
        h = (s-g)>>low
        if h:
            samples += (g-1)//256+(g+h-1)//256
    saved = totals["anchors"]-samples
    require(saved>=0,totals)
    return totals | dict(anchors=samples,live=totals["live"]-4*saved,
                         stores=totals["stores"]-saved)


def work(high,upper):
    """Physical slab search counts from an ordinary array of high positions."""
    stops = [bisect_left(high,b) for b in range(256,upper,256)]
    m = len(high)
    for i,x in enumerate(high):
        a = (i//256)*256
        b = a+256
        lo = high[a]//256 if a else 0
        hi = high[b]//256 if b<m else len(stops)
        reads = int(a>0)+int(b<m)+int(lo>0)
        target = x//256
        require(lo<=target<=hi,(lo,target,hi))
        # Test the target slab number itself as a comparison oracle.
        # The Rust implementation uses the cumulative rank directory.
        while hi>lo:
            mid = (hi+lo)//2
            reads += 1
            require((target>mid)==(stops[mid]<=i),(mid,target,i))
            if target>mid:
                lo = mid+1
            else:
                hi = mid
        require(lo==target and reads<=27,(lo,target,reads))
        yield reads,1+(x%256)//64


def accesses(rows):
    subjects = {s:i for i,s in enumerate(sorted({r[0] for r in rows}))}
    size = len(subjects)
    table = {}
    grouped = defaultdict(list)
    for s,p,_ in rows:
        if not grouped[p] or grouped[p][-1]!=s:
            grouped[p].append(s)
    for p,values in grouped.items():
        g = len(values)
        low = posting(size,g)[0]
        h = (size-g)>>low
        positions = [i+((subjects[s]-i)>>low) for i,s in enumerate(values)]
        visits = work(positions,g+h) if h else [(0,0)]*g
        for i,(s,cost) in enumerate(zip(values,visits,strict=True)):
            table[s,p] = *cost,int(low>0)+int(i*low%64+low>64)
    totals = [0]*3
    history = {}
    for k,(_,p,s) in enumerate(sorted((o,p,s) for s,p,o in rows),1):
        visit = table[s,p]
        for i in range(3):
            totals[i] += visit[i]
        if k in prior.STOPS or k==len(rows):
            history[str(k)] = list(totals)
    return history


def verify(row,head,desc,stop,cap,history,formula):
    pack = row["packed"]
    require(len(pack)==9 and all(type(x) is int and 0<=x<=prior.HIGH for x in pack),row)
    if cap is None or desc["key"] is not None:
        require(not any(pack),row)
        prior_head = head | dict(env=head["env"].copy())
        prior_head["env"].pop("TL_SUCCINCT_MONOTONE_DIRECTORY")
        a98.verify(row,prior_head,desc,stop,cap,{})
        return
    quote,words,samples,lookups,high,low,miss,reads,stores = pack
    require((words,samples,stores)==tuple(formula[k] for k in ("words","anchors","stores")),row)
    require(pack[3:6]==history[str(stop)] and not miss and not reads,row)
    require(lookups<=27*stop and high<=4*stop and low<=2*stop,row)
    require(quote<=row["reads"],row)
    n,m,s,p,o = desc["edges"],desc["groups"],head["subjects"],head["predicates"],head["objects"]
    split = head["env"].get("TL_SUCCINCT_MONOTONE_FRONTIER")=="split"
    price = grant(n,m,s,p,o,row["source"][0],split,cap,formula["live"])
    require(tuple(row["receipt"][2:5])==price and price[0]<=32<<20,row)


def compare(control,row):
    a,b = control["receipt"],row["receipt"]
    require(a[:2]==b[:2] and a[5:]==b[5:],row)
    before,after = control["packed"],row["packed"]
    saved = before[2]-after[2]
    require(saved>=0 and before[:2]==after[:2] and after[8]+saved==before[8],row)
    require(all(x-y==4*saved for x,y in zip(a[2:5],b[2:5],strict=True)),row)
    expected = control | dict(receipt=b,packed=after,reads=control["reads"]-before[7],
                              buffered=control["buffered"]-saved)
    require(expected==row,(row,expected))


def audit(graph,folder=ARCHIVE,data=None):
    history = json.loads((folder/f"{graph}.json").read_text())
    if data is not None or graph not in prior.DUMPS:
        require(accesses(prior.fixture(graph,data))==history,graph)
    head,requests,basic,shared = a99.audit(graph)
    census = json.loads((a98.ARCHIVE/f"{graph}.json").read_text())
    formula = slab_exact(head["subjects"],census["groups"])
    expected = images(a98.ARCHIVE/"packed",graph)
    ledgers = {}
    driver = None
    for policy,settings in POLICIES.items():
        h,queries,visits = prior.audit(graph,folder/policy,data,pin=PIN,
            options=prior.OPTIONS | settings,caps=(CAP,),
            checker=lambda *args:verify(*args,history,formula))
        require(queries==requests and images(folder/policy,graph)==expected,policy)
        require(all(head[k]==h[k] for k in head if k not in ("pin","driver","env")),h)
        require(driver is None or driver==h["driver"],h)
        driver = h["driver"]
        ledgers[policy] = visits
        control = shared["joint"] if policy=="joint" else basic["packed"]
        for key,batch in visits.items():
            require(control[key][None]==batch[None],key)
            if key[1]:
                require(control[key]==batch,key)
            else:
                compare(control[key][CAP],batch[CAP])
    return head,requests,shared,ledgers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("output","data","driver",*prior.ARMS):
        parser.add_argument("--"+flag,type=Path)
    parser.add_argument("--graph",choices=prior.GRAPHS)
    args = parser.parse_args()
    if args.output and not all(getattr(args,k) for k in ("data","driver",*prior.ARMS)):
        parser.error("replay needs input data and all four workers")
    for graph in (args.graph,) if args.graph else prior.GRAPHS:
        if args.output:
            args.output.mkdir(parents=True,exist_ok=True)
            with (args.output/f"{graph}.json").open("x") as fp:
                print(json.dumps(accesses(prior.fixture(graph,args.data)),separators=(",",":")),file=fp)
            for policy,settings in POLICIES.items():
                folder = args.output/policy
                folder.mkdir(parents=True,exist_ok=True)
                job = argparse.Namespace(**(vars(args) | dict(output=folder)))
                prior.record(graph,job,pin=PIN,options=prior.OPTIONS | settings,caps=(CAP,))
        _,requests,controls,ledgers = audit(graph,args.output or ARCHIVE,args.data)
        key = "stream",0,requests[0]["edges"]
        old,new = (v["joint"][key][CAP] for v in (controls,ledgers))
        print(graph,old["receipt"][2],new["receipt"][2],old["reads"],new["reads"],new["packed"])


if __name__ == "__main__":
    main()
