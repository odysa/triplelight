"""A94. Replay the A93 tapes, separating arena admission, bounds and exact mass."""

import argparse
import json
from pathlib import Path

import monotone_check as prior
from evidence import RESULTS, require

PIN = "b4d120acb1505bdcf69bd5cb08bffef321bc14d5"
ARCHIVE = RESULTS / "handoff-a94"
CAPS = prior.CAPS[1:]
FIT = dict(TL_SUCCINCT_MONOTONE_ARENA="fit")
BOUND = dict(TL_SUCCINCT_MONOTONE_SUBTREE="bound")
ONCE = dict(TL_SUCCINCT_MONOTONE_SUBTREE="once")
POLICIES = dict(fit=FIT, bound=BOUND, once=ONCE, joint=ONCE | FIT)


def verify(row, head, desc, stop, cap):
    env = head["env"]
    fitted = env.get("TL_SUCCINCT_MONOTONE_ARENA") == "fit"
    mode = env.get("TL_SUCCINCT_MONOTONE_SUBTREE")
    prior.verify(row, head, desc, stop, cap, fitted)
    extra = row["subtree"]
    require(len(extra) == 4 and all(type(x) is int and 0 <= x <= prior.HIGH for x in extra), row)
    if cap is None:
        require(not any(extra), row)
        return
    probes, edges, reads, batches = extra
    require(probes <= edges <= desc["edges"] and reads <= row["reads"], row)
    require(not edges or probes and mode == "once", row)
    require(not reads or probes, row)
    require(not batches or mode and batches <= row["receipt"][9], row)
    if fitted:
        n,_,need,stage,live,*_ = row["receipt"]
        _,_,_,base = prior.charge(n,desc["groups"],head["objects"],head["predicates"],
                                  head["subjects"],0,desc["key"] is not None)
        require(need <= (64 << 10) + max(stage,live + base,4*(n+n//2)), row)


def images(folder, graph):
    with (folder/f"{graph}.jsonl").open() as fp:
        return [{k:row[k] for k in ("arm","config","image","bytes","receipt")}
                for row in map(json.loads, fp) if "arm" in row]


def audit(graph, folder=ARCHIVE, data=None):
    ref, requests, control = prior.audit(graph)
    prebuilt = images(prior.ARCHIVE,graph)
    driver = None
    records = {"a93":control}
    for policy, settings in POLICIES.items():
        head, queries, batches = prior.audit(graph, folder/policy, data, pin=PIN,
            options=prior.OPTIONS | settings, caps=CAPS, checker=verify)
        require(queries == requests and images(folder/policy,graph) == prebuilt, policy)
        require(all(ref[k] == head[k] for k in ref if k not in ("driver","pin","env")), head)
        require(driver is None or driver == head["driver"], policy)
        driver = head["driver"]
        records[policy] = batches
    for key, baseline in control.items():
        for policy in POLICIES:
            public = records[policy][key][None]
            require(public == baseline[None] | dict(subtree=[0]*4), public)
        for cap in CAPS:
            old = baseline[cap]
            fit, bound, once, both = (records[p][key][cap] for p in POLICIES)
            require(bound["receipt"][2] == once["receipt"][2] == old["receipt"][2], key)
            require(fit["receipt"][2] == both["receipt"][2] <= old["receipt"][2], key)
            require(once["receipt"][8] <= bound["receipt"][8] <= old["receipt"][8], key)
            require(both["receipt"][8] <= fit["receipt"][8], key)
            if key[0] in ("flat","clip"):
                require(bound == once == old | dict(subtree=[0]*4), key)
                require(both == fit, key)
    return ref,requests,records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("output","data","driver",*prior.ARMS):
        parser.add_argument("--"+flag,type=Path)
    parser.add_argument("--graph",choices=prior.GRAPHS)
    args = parser.parse_args()
    folder = args.output or ARCHIVE
    if args.output and not all(getattr(args,k) for k in ("data","driver",*prior.ARMS)):
        parser.error("replay needs input data and all four workers")
    for graph in (args.graph,) if args.graph else prior.GRAPHS:
        if args.output:
            for policy, settings in POLICIES.items():
                folder_policy = folder/policy
                folder_policy.mkdir(parents=True, exist_ok=True)
                copy = argparse.Namespace(**(vars(args) | dict(output=folder_policy)))
                prior.record(graph, copy, pin=PIN, options=prior.OPTIONS | settings, caps=CAPS)
        _,requests,records = audit(graph,folder,args.data)
        for i,desc in enumerate(requests):
            key = ("stream",i,desc["edges"])
            trial = [records[p][key][CAPS[-1]] for p in records]
            print(graph,("OPS","POS")[i],desc["edges"],
                  [r["receipt"][8] for r in trial],trial[-1]["subtree"])


if __name__ == "__main__":
    main()
