"""A96. Compare simultaneous list admission and direct owner lookup on A93 tapes."""

import argparse
from pathlib import Path

from evidence import RESULTS,require
from handoff_check import images
import monotone_check as prior

PIN = "e80f43c6423c12ff84571432d5912eaf6807db59"
ARCHIVE = RESULTS / "split-a96"
CAP = 131072
SPLIT = dict(TL_SUCCINCT_MONOTONE_FRONTIER="split")
DIRECT = dict(TL_SUCCINCT_MONOTONE_OWNERS="direct")
POLICIES = dict(split=SPLIT, direct=DIRECT, joint=SPLIT | DIRECT)
RESERVE = 64 << 10


def queue_limit(n, m, depth, split):
    old = 8*((n*(4+depth.bit_length())+63)//64 + 2*(depth+2))
    if not split:
        return old
    u = m-1
    # Enumerate common row coefficients. The two children share a
    # low width and the parent takes the remaining coefficient.
    def bits(k):
        tails = min(2*(u >> a)+(u >> (k-2-a)) for a in range(7) if 0 <= k-2-a <= 6)
        return n*k + depth*(u >> (k-1)) + tails
    witness = min(map(bits,range(2,15)))
    return min(old,8*((witness+63)//64 + 2*(depth+3)))


def charge(n, m, objects, predicates, subjects, fixed, split, direct, cap=CAP):
    limit = queue_limit(n,m,(objects-1).bit_length(),split)
    arena = min(n,cap)
    route = limit + 4*(arena + arena//2)
    _,stage,live,_ = prior.charge(n,m,objects,predicates,subjects,cap,fixed)
    if direct:
        stage = live = 0
    return RESERVE+max(stage,live+route),stage,live


def verify(row, head, desc, stop, cap):
    settings = head["env"]
    split = settings.get("TL_SUCCINCT_MONOTONE_FRONTIER") == "split"
    direct = settings.get("TL_SUCCINCT_MONOTONE_OWNERS") == "direct"
    expected = stop if direct and cap is not None else 0
    count, reads = row["owner"] if direct else (0,0)
    require(direct or "owner" not in row,row)
    require(type(count) is int and count == expected and type(reads) is int
            and 0 <= reads <= row["reads"] and (expected or not reads),row)
    if cap is None:
        prior.verify(row,head,desc,stop,cap)
        return
    n,m = desc["edges"],desc["groups"]
    fixed = desc["key"] is not None
    objects,predicates,subjects = (head[k] for k in ("objects","predicates","subjects"))
    args = n,m,objects,predicates,subjects,fixed
    required = charge(*args,split,direct,cap)
    data = list(row["receipt"])
    require(tuple(data[2:5]) == required and required[0] <= 32 << 20,row)
    require(data[7] <= queue_limit(n,m,(objects-1).bit_length(),split),row)
    require(type(row["sorted"]) is int and row["sorted"] >= m,row)
    # Restore only the three already checked admission fields and the
    # omitted PS owner sort. Run all other A93 invariants unchanged.
    data[2:5] = charge(*args,False,False,cap)
    baseline = row | dict(receipt=data, sorted=row["sorted"] +
                          m*int(direct and not fixed and predicates>1))
    prior.verify(baseline,head,desc,stop,cap)


def audit(graph,folder=ARCHIVE,data=None):
    head, requests, cases = prior.audit(graph)
    expected = images(prior.ARCHIVE,graph)
    ledgers = {"a93":cases}
    driver = None
    for policy, settings in POLICIES.items():
        h, queries, visits = prior.audit(graph,folder/policy,data,pin=PIN,
            options=prior.OPTIONS | settings,caps=(CAP,),checker=verify)
        require(queries == requests and images(folder/policy,graph) == expected,policy)
        require(all(head[k] == h[k] for k in head if k not in ("pin","driver","env")), h)
        require(driver is None or driver == h["driver"], h)
        driver = h["driver"]
        ledgers[policy] = visits
    prices = {}
    for key, batch in cases.items():
        for policy in POLICIES:
            extra = dict(owner=[0,0]) if policy != "split" else {}
            require(ledgers[policy][key][None] == batch[None] | extra,key)
        original, split, direct, both = (visits[key][CAP] for visits in ledgers.values())
        for left,right in ((original,split),(direct,both)):
            a,b = left["receipt"],right["receipt"]
            require(all(right[k] == left[k] for k in left if k != "receipt"),key)
            require(a[:2] == b[:2] and a[3:] == b[3:] and b[2] <= a[2],key)
        a,b = original["receipt"],direct["receipt"]
        require(a[:2] == b[:2] and a[5:] == b[5:] and b[2] <= a[2],key)
        # The resident map is built once before the first external hit.
        # Infer its construction cost from every prefix separately.
        charges = (original["reads"]-direct["reads"]+direct["owner"][1],
                   original["buffered"]-direct["buffered"],original["sorted"]-direct["sorted"])
        require(min(charges) >= 0 and prices.setdefault(key[:2],charges) == charges,key)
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
            for policy,settings in POLICIES.items():
                folder = args.output/policy
                folder.mkdir(parents=True,exist_ok=True)
                job = argparse.Namespace(**(vars(args) | dict(output=folder)))
                prior.record(graph,job,pin=PIN,options=prior.OPTIONS | settings,caps=(CAP,))
        _,requests,ledgers = audit(graph,args.output or ARCHIVE,args.data)
        for i,desc in enumerate(requests):
            visits = [v["stream",i,desc["edges"]][CAP] for v in ledgers.values()]
            print(graph,("OPS","POS")[i],[r["receipt"][2] for r in visits],
                  visits[0]["reads"],visits[-1]["reads"])


if __name__ == "__main__":
    main()
