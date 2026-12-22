"""A99. Charge shared predicate census and verify all owner and Y decisions."""

import argparse
import json
from pathlib import Path

from evidence import RESULTS, require
from handoff_check import images
import monotone_check as prior
import packed_check as packed
from packed_cost import exact
from split_check import CAP, SPLIT

PIN = "7e9ff65b4dcee45e0b9b6caed17d392b9ab88473"
ARCHIVE = RESULTS / "census-a99"
LEAVES = packed.PACKED | dict(TL_SUCCINCT_MONOTONE_CENSUS="leaves")
POLICIES = dict(leaves=LEAVES, joint=LEAVES | SPLIT)


def verify(row,head,desc,stop,cap,census):
    if cap is not None and desc["key"] is None:
        # New leaf order initializes each numeric bin to an unused
        # sentinel before the source stream writes its header.
        row = row | dict(buffered=row["buffered"]-head["predicates"])
    packed.verify(row,head,desc,stop,cap,census)


def compare(reference,trial,p):
    separate,shared = reference["packed"][0],trial["packed"][0]
    require(0<=shared<=separate, (separate,shared))
    expected = reference | dict(
        reads=reference["reads"]-2*separate+shared,
        buffered=reference["buffered"]+p,
        packed=[shared,*reference["packed"][1:]])
    require(trial==expected,(trial,expected))


def audit(graph,folder=ARCHIVE,data=None):
    census = json.loads((packed.ARCHIVE/f"{graph}.json").read_text())
    if data is not None or graph not in prior.DUMPS:
        require(packed.accesses(prior.fixture(graph,data))==census,graph)
    head,requests,controls = packed.audit(graph)
    p = head["predicates"]
    census["exact"] = exact(head["subjects"],census["groups"])
    expected = images(packed.ARCHIVE/"packed",graph)
    ledgers = {}
    driver = None
    prices = {}
    for policy,settings in POLICIES.items():
        h,queries,visits = prior.audit(graph,folder/policy,data,pin=PIN,
            options=prior.OPTIONS | settings,caps=(CAP,),
            checker=lambda *args:verify(*args,census))
        require(queries==requests and images(folder/policy,graph)==expected,policy)
        require(all(head[k]==h[k] for k in head if k not in ("pin","driver","env")),h)
        require(driver is None or driver==h["driver"],h)
        driver = h["driver"]
        ledgers[policy] = visits
        control = controls["joint" if policy=="joint" else "packed"]
        for key,batch in visits.items():
            require(control[key][None]==batch[None],key)
            if key[1]:
                require(control[key]==batch,key)
            else:
                visit = batch[CAP]
                compare(control[key][CAP],visit,p)
                x = visit["packed"][0]
                require(prices.setdefault(key[0],x)==x,key)
    return head,requests,controls,ledgers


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
            for policy,settings in POLICIES.items():
                folder = args.output/policy
                folder.mkdir(parents=True,exist_ok=True)
                job = argparse.Namespace(**(vars(args) | dict(output=folder)))
                prior.record(graph,job,pin=PIN,options=prior.OPTIONS | settings,caps=(CAP,))
        _,requests,controls,ledgers = audit(graph,args.output or ARCHIVE,args.data)
        key = "stream",0,requests[0]["edges"]
        old,new = (v["joint"][key][CAP] for v in (controls,ledgers))
        print(graph,old["packed"][0],new["packed"][0],old["reads"],new["reads"])


if __name__ == "__main__":
    main()
