"""A98. Replay and price every packed subject access on A93 requests."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from evidence import RESULTS, require
from handoff_check import images
import monotone_check as prior
from packed_cost import exact, grant, posting
import source_check as a97
import split_check as a96

PIN = "60209fd429572f5d4b3c4eefa1f7cc1e4ff72536"
ARCHIVE = RESULTS / "packed-a98"
PACKED = dict(TL_SUCCINCT_MONOTONE_OWNERS="packed")
POLICIES = dict(packed=PACKED, joint=PACKED | a96.SPLIT)


def accesses(rows):
    """Predict query scratch accesses from plain triples, independent of the image."""
    subjects = {s:i for i,s in enumerate(sorted({s for s,_,_ in rows}))}
    grouped = defaultdict(list)
    for s,p,_ in rows:
        posting_list = grouped[p]
        if not posting_list or posting_list[-1]!=s:
            posting_list.append(s)
    size = len(subjects)
    table = {}
    for p,values in grouped.items():
        low,_,anchors,_ = posting(size,len(values))
        for i,s in enumerate(values):
            pos = i + ((subjects[s]-i)>>low)
            if i%64==0:
                base = pos//64
            upper = 0 if not anchors or i%64==0 else pos//64-base+1
            lower = 0 if not low or upper>8 else 1+int(i*low%64+low>64)
            table[s,p] = int(bool(anchors)), min(8,upper), lower, int(upper>8)
    votes = [0]*4
    history = {}
    for k,(_,p,s) in enumerate(sorted((o,p,s) for s,p,o in rows),1):
        row = table[s,p]
        for i in range(4):
            votes[i] += row[i]
        if k in prior.STOPS or k==len(rows):
            history[str(k)] = list(votes)
    return dict(groups=[len(grouped[p]) for p in sorted(grouped)],stops=history)


def verify(row,head,desc,stop,cap,census):
    pack = row["packed"]
    require(len(pack)==9 and all(type(x) is int and 0<=x<=prior.HIGH for x in pack),row)
    if cap is None or desc["key"] is not None:
        require(not any(pack),row)
        a97.verify(row,head,desc,stop,cap)
        return
    before,words,samples,anchors,upper,lower,miss,reads,stores = pack
    n,m,s,p,o = desc["edges"],desc["groups"],head["subjects"],head["predicates"],head["objects"]
    require(before+reads<=row["reads"] and (miss or reads==0) and miss<=stop,row)
    require(anchors<=stop and upper<=8*anchors and lower<=2*stop,row)
    require(pack[3:7]==census["stops"][str(stop)],row)
    formula = census["exact"]
    require((words,samples,stores)==tuple(formula[k] for k in ("words","anchors","stores")),row)
    split = head["env"].get("TL_SUCCINCT_MONOTONE_FRONTIER")=="split"
    data = list(row["receipt"])
    expected = grant(n,m,s,p,o,row["source"][0],split,cap,formula["live"])
    require(tuple(data[2:5])==expected and expected[0]<=32<<20,row)
    # Restore the prior u32 map after independently checking the packed
    # cost. This keeps all of the original source and Y invariants live.
    regular = a96.charge(n,m,o,p,s,False,split,False,cap)
    live = regular[2]
    stage = max(live,4*m+row["source"][1])
    arena = min(n,cap)
    route = a96.queue_limit(n,m,(o-1).bit_length(),split)+4*(arena+arena//2)
    data[2:5] = [a96.RESERVE+max(stage,live+route),stage,live]
    restored = row | dict(receipt=data,buffered=row["buffered"]-p-stores+m)
    a97.verify(restored,head,desc,stop,cap)


def audit(graph,folder=ARCHIVE,data=None):
    census = json.loads((folder/f"{graph}.json").read_text())
    if data is not None or graph not in prior.DUMPS:
        require(accesses(prior.fixture(graph,data))==census,graph)
    head,requests,cases = prior.audit(graph,a97.ARCHIVE/"stream",pin=a97.PIN,
        options=prior.OPTIONS | a97.STREAM,caps=(a96.CAP,),checker=a97.verify)
    expected = images(a97.ARCHIVE/"stream",graph)
    groups = census["groups"]
    require(len(groups)==head["predicates"] and sum(groups)==requests[0]["groups"],groups)
    census["exact"] = exact(head["subjects"],groups)
    ledgers = {"stream":cases}
    driver = None
    for policy,settings in POLICIES.items():
        h,queries,visits = prior.audit(graph,folder/policy,data,pin=PIN,
            options=prior.OPTIONS | settings,caps=(a96.CAP,),
            checker=lambda *args:verify(*args,census))
        require(queries==requests and images(folder/policy,graph)==expected,policy)
        require(all(head[k]==h[k] for k in head if k not in ("pin","driver","env")),h)
        require(driver is None or driver==h["driver"],h)
        driver = h["driver"]
        ledgers[policy] = visits
    prices = {}
    for key,batch in cases.items():
        blank = dict(packed=[0]*9)
        for policy in POLICIES:
            require(ledgers[policy][key][None]==batch[None] | blank,key)
        stream,packed,joint = (v[key][a96.CAP] for v in ledgers.values())
        require(all(packed[k]==joint[k] for k in packed if k!="receipt"),key)
        a,b,c = (v["receipt"] for v in (stream,packed,joint))
        require(a[:2]==b[:2]==c[:2] and a[5:]==b[5:]==c[5:] and b[3:]==c[3:] and c[2]<=b[2],key)
        require(all(stream[k]==packed[k] for k in stream if k not in ("reads","buffered","receipt")),key)
        if key[1]:
            require(packed==stream | blank,key)
            continue
        before,*_,reads,stores = packed["packed"]
        require(prices.setdefault(key[0],before)==before,key)
        require(packed["reads"]==stream["reads"]+before+reads,key)
        require(packed["buffered"]==stream["buffered"]+head["predicates"]+stores-a[1],key)
    return head,requests,ledgers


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
            census = accesses(prior.fixture(graph,args.data))
            args.output.mkdir(parents=True,exist_ok=True)
            with (args.output/f"{graph}.json").open("x") as fp:
                print(json.dumps(census,separators=(",",":")),file=fp)
            for policy,settings in POLICIES.items():
                folder = args.output/policy
                folder.mkdir(parents=True,exist_ok=True)
                job = argparse.Namespace(**(vars(args) | dict(output=folder)))
                prior.record(graph,job,pin=PIN,options=prior.OPTIONS | settings,caps=(a96.CAP,))
        _,requests,ledgers = audit(graph,args.output or ARCHIVE,args.data)
        key = "stream",0,requests[0]["edges"]
        old,_,both = (v[key][a96.CAP] for v in ledgers.values())
        print(graph,old["receipt"][2:5],both["receipt"][2:5],both["packed"])


if __name__ == "__main__":
    main()
