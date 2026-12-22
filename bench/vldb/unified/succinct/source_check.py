"""A97. Price and verify streaming PS owners with the resident table held fixed."""

import argparse
from pathlib import Path

from evidence import RESULTS, require
from handoff_check import images
import monotone_check as prior
import split_check as a96

PIN = "9e9481539efe825bec8d9c7765c7a06041a3c19e"
ARCHIVE = RESULTS / "source-a97"
STREAM = dict(TL_SUCCINCT_MONOTONE_OWNERS="stream")
POLICIES = dict(stream=STREAM,joint=STREAM | a96.SPLIT)


def ceiling(m,s,d):
    if d==0 and m==s:
        return 0
    u = s-1
    bits = min((a+b+2)*m + d*(u >> (a+b+1)) + 2*(u >> a) + (u >> b)
               for a in range(7) for b in range(7))
    return 8*((bits+63)//64 + 2*(d+3))


def verify(row,head,desc,stop,cap):
    extra = row["source"]
    require(len(extra)==4 and all(type(x) is int and 0<=x<=prior.HIGH for x in extra),row)
    if cap is None or desc["key"] is not None:
        require(not any(extra),row)
        a96.verify(row,head,desc,stop,cap)
        return
    d,limit,peak,queued = extra
    n,m,s,p = desc["edges"],desc["groups"],head["subjects"],head["predicates"]
    require((p-1).bit_length()<=d<=15 and limit==ceiling(m,s,d),row)
    require(peak<=limit and peak%8==0 and (peak==0)==(queued==0),row)
    require(m*int(m>s) <= queued <= m*(d+int(m>s)),row)
    data = list(row["receipt"])
    require(row["buffered"] >= queued+m+data[8]+data[9],row)
    split = head["env"].get("TL_SUCCINCT_MONOTONE_FRONTIER")=="split"
    regular = a96.charge(n,m,head["objects"],p,s,False,split,False,cap)
    live = regular[2]
    stage = max(live,4*m+limit)
    arena = min(n,cap)
    route = a96.queue_limit(n,m,(head["objects"]-1).bit_length(),split) + 4*(arena+arena//2)
    grant = a96.RESERVE+max(stage,live+route)
    require(data[2:5]==[grant,stage,live] and grant<=32<<20,row)
    data[2:5] = regular
    a96.verify(row | dict(receipt=data),head,desc,stop,cap)


def audit(graph,folder=ARCHIVE,data=None):
    head,requests,cases = prior.audit(graph)
    expected = images(prior.ARCHIVE,graph)
    direct = prior.audit(graph,a96.ARCHIVE/"direct",pin=a96.PIN,
                         options=prior.OPTIONS | a96.DIRECT,caps=(a96.CAP,),checker=a96.verify)[2]
    ledgers = {"a93":cases,"direct":direct}
    driver = None
    for policy,settings in POLICIES.items():
        h,queries,visits = prior.audit(graph,folder/policy,data,pin=PIN,
            options=prior.OPTIONS | settings,caps=(a96.CAP,),checker=verify)
        require(queries==requests and images(folder/policy,graph)==expected,policy)
        require(all(head[k]==h[k] for k in head if k not in ("pin","driver","env")),h)
        require(driver is None or driver==h["driver"],h)
        driver=h["driver"]
        ledgers[policy]=visits
    prices = {}
    for key,batch in cases.items():
        for policy in POLICIES:
            require(ledgers[policy][key][None]==batch[None] | dict(source=[0]*4),key)
        original,lookup,stream,both=(v[key][a96.CAP] for v in ledgers.values())
        require(all(stream[k]==both[k] for k in stream if k!="receipt"),key)
        a,b,c=(v["receipt"] for v in (original,stream,both))
        require(a[:2]==b[:2]==c[:2] and a[4:]==b[4:]==c[4:] and b[3]==c[3] and c[2]<=b[2],key)
        require(original["sorted"]==stream["sorted"],key)
        if key[1]:
            require(stream==original | dict(source=[0]*4),key)
            continue
        price = (stream["reads"]-lookup["reads"]+lookup["owner"][1],
                 stream["buffered"]-lookup["buffered"],*stream["source"])
        require(min(price)>=0 and prices.setdefault(key[0],price)==price,key)
        require(price[1]>=stream["source"][3]+a[1],key)
    return head,requests,ledgers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("output","data","driver",*prior.ARMS):
        parser.add_argument("--"+flag,type=Path)
    parser.add_argument("--graph",choices=prior.GRAPHS)
    args = parser.parse_args()
    if args.output and not all(getattr(args,k) for k in ("data","driver",*prior.ARMS)):
        parser.error("replay needs input data and four workers")
    for graph in (args.graph,) if args.graph else prior.GRAPHS:
        if args.output:
            for policy,settings in POLICIES.items():
                folder=args.output/policy
                folder.mkdir(parents=True,exist_ok=True)
                job=argparse.Namespace(**(vars(args) | dict(output=folder)))
                prior.record(graph,job,pin=PIN,options=prior.OPTIONS | settings,caps=(a96.CAP,))
        _,requests,ledgers=audit(graph,args.output or ARCHIVE,args.data)
        key = "stream",0,requests[0]["edges"]
        old,_,stream,both=(v[key][a96.CAP] for v in ledgers.values())
        print(graph,old["receipt"][2:5],both["receipt"][2:5],
              old["reads"],stream["reads"],stream["source"])


if __name__ == "__main__":
    main()
