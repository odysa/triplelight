"""Validate complete rows, exact lexical agreement and decimal values."""
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path
from statistics import median
import sys
from workload import answers, queries

ROOT = Path(__file__).parent


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def verify(folder, refs, modes=("arena","inline","split"), terms=None):
    observations = {}
    if terms is None:
        terms = {}
    for mode in modes:
        times = defaultdict(list)
        route = {}
        peak = {}
        with (folder/f"{mode}.tsv").open() as f:
            for line in f:
                m,key,i,strategy,reserved,build,ns,raw = line.rstrip().split("\t")
                require(m==mode and int(i)==len(times[key]) and int(build)>0 and int(ns)>0,line)
                require(strategy==route.setdefault(key,strategy),line)
                require(int(reserved)>=0 and peak.setdefault(key,int(reserved))==int(reserved),line)
                require(strategy=="ordinary" or mode in ("split","residual"),line)
                binding, = json.loads(raw)["results"]["bindings"]
                term=binding["n"]
                datatype,value = refs[key]
                require(term["datatype"]=="http://www.w3.org/2001/XMLSchema#"+datatype,line)
                require(Decimal(term["value"])==Decimal(value),(line,value))
                require(terms.setdefault(key,term)==term,line)
                times[key].append(int(ns))
        require(times.keys()==refs.keys() and all(len(t)==4 for t in times.values()),mode)
        observations[mode]=times
    return observations, route, peak


def show(observations, route, peak):
    for key in route:
        print(key, route[key], peak[key], *(round(median(t[key])/1000,2) for t in observations.values()))


if __name__=="__main__":
    refs=json.loads((ROOT/"expected.json").read_text())
    require(refs==answers(Path(sys.argv[1])),"independent answers")
    require((ROOT/"queries.tsv").read_text()=="".join(f"{k}\t{q}\n" for k,q in queries()),"query text")
    for name in sys.argv[2:]:
        show(*verify(Path(name), refs))
