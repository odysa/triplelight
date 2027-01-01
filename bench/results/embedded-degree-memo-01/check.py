"""Validate complete ordered streams and both right-degree cache ablations."""
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
KEYS = ("multiple_bgps/151", "multiple_bgps/435", "multiple_bgps/144")
MODELS = {"full": 24576, "tiny": 16384, "small": 32768, "medium": 131072}


def read(name):
    with (ROOT/name).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def require(ok, row):
    if not ok:
        raise ValueError(row)


def replay(name, models, trials, refs):
    records = read(name+".tsv")
    expected = [(t,p,k,models[(t+i+p)%len(models)]) for t in range(trials)
                for i,k in enumerate(KEYS) for p in range(len(models))]
    require(len(records)==len(expected), name)
    counters = {}
    for model in models:
        log = (ROOT/f"{name}ids-{model}-1024.err").read_text()
        require("edges=1253567798" in log and "predicates=8604" in log, model)
        counters[model] = re.findall(r"^degree_memo calls=(\d+) hits=(\d+) negative=(\d+) bypassed=(\d+)",log,re.M)
        require(len(counters[model])==len(KEYS)*trials,model)
        rss, = re.findall(r"(\d+)  maximum resident set size",log)
        print(name, model, "process RSS", rss)
    counts, times, workspace = {}, {}, {}
    for r,(t,p,k,m) in zip(records, expected):
        require([int(r["trial"]),int(r["pos"]),r["key"],r["mode"]]==[t,p,k,f"ids-{m}-1024"], r)
        require(r["answer"]==refs[k] and r["state"]=="ok" and int(r["spill"])==0, r)
        peak = int(r["peak"])
        require(0 < peak <= 1<<20, r)
        require(workspace.setdefault(k,peak-MODELS[m])==peak-MODELS[m], r)
        calls,hits,zero,skip = map(int,counters[m][t*3+KEYS.index(k)])
        require(calls==counts.setdefault(k,calls) and 0<=zero<=hits<=calls and 0<=skip<=calls-hits,r)
        require(m!="full" or not skip, r)
        ns = int(r["ns"])
        require(0<ns<60_000_000_000, r)
        times[t,k,m] = ns
        print(k,t,m,round(ns/1e9,4),peak,"hit %",round(100*hits/calls,2),"miss",calls-hits,"bypass",skip)
    for t in range(trials):
        print("total",t,[(m,round(sum(times[t,k,m] for k in KEYS)/1e9,3)) for m in models])
    for k in KEYS:
        print(k,"relative to full",[(m,round(sum(times[t,k,m] for t in range(trials))/
                                  sum(times[t,k,"full"] for t in range(trials)),4)) for m in models])


if __name__=="__main__":
    refs = {r["key"]:r["answer"] for r in read("../embedded-star-groups-03/pivot1646.tsv")
            if r["panel"]=="audit" and r["state"]=="ok" and r["key"] in KEYS}
    require(set(refs)==set(KEYS), "reference coverage")
    replay("capacity",["full","small","medium"],1,refs)
    replay("compact",["full","tiny"],2,refs)
