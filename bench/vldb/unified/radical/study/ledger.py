#!/usr/bin/env python3
"""Isolated, mirrored diagnostics on generated graphs and approved structural inputs."""

import argparse
from collections import defaultdict
import gzip
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import platform
import re
from statistics import median
import subprocess
import sys

CASES = ("identical", "cluster", "stripe", "five", "hub", "random", "wide")
DEFAULT = ("balanced", "three", "six", "flat", "local")
SHAPES = ("runs", "classes", "vertical", "horizontal", "best")
LAYOUTS = DEFAULT + SHAPES + tuple(
    f"{shape}-{mode}" for shape in ("balanced", "flat", "local") + SHAPES
    for mode in ("forward", "reverse"))
TIMES = ("build", "encode", "open", "validate")
REAL = ("ontology", "citations")
OPS = ("member", "forward", "prefix_count", "reverse", "predicates", "common",
       "intersection", "star", "spo", "sop", "pso", "pos", "osp", "ops")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def schedule(manifest):
    for graph in manifest["graphs"]:
        for turn in range(1 if graph in REAL else manifest["turns"]):
            for variant in manifest["layouts"][::1 if turn%2 == 0 else -1]:
                yield graph, turn, variant


def parse(raw, structural=False):
    info, operators = {}, {}
    for line in raw.splitlines():
        values = dict(token.split("=",1) for token in line.split())
        name = values.pop("op", None)
        field = values.pop("ns", None)
        record = {k:int(v) if v.isdigit() else v for k,v in values.items()}
        if name is None:
            info.update(record)
        else:
            if name in operators:
                raise ValueError("duplicate observation")
            samples = list(map(int,field.split(",")))
            if len(samples)!=(3 if name=="star" else 1 if name in OPS[-6:] else 127):
                raise ValueError("missing query calls")
            operators[name] = record if structural else record | {"ns": samples}
    if info.get("validate", 0) > info["open"]:
        raise ValueError("validation timer outside open")
    if structural:
        for key in TIMES:
            info.pop(key,None)
    if (set(operators)!=set(OPS) or info.get("verified")!=6 or info["metered"]!="true"
            or any(operators[k]["sum"]!=info["n"] for k in OPS[-6:])):
        raise ValueError("incomplete verification")
    return dict(info=info,ops=operators)


def attempt(args,graph,variant):
    structural = graph in REAL
    command = [args.exe,variant]
    if structural:
        command.extend(["file",args.sources/f"l4-pilot-{graph}"/"rows.bin"])
    else:
        command.extend([graph,str(args.rows)])
    timed = not structural and platform.system() in ("Darwin","Linux")
    if timed:
        command = ["/usr/bin/time", "-lp" if platform.system()=="Darwin" else "-v", *command]
    event = {}
    try:
        proc = subprocess.run(command,capture_output=True,text=True,timeout=240)
        event["exit"] = proc.returncode
        if proc.returncode:
            raise RuntimeError(proc.stderr[:1500])
        event.update(parse(proc.stdout,structural))
        if timed:
            if platform.system()=="Darwin":
                peak = re.search(r"(\d+)\s+maximum resident set size",proc.stderr)
                event["rss_bytes"] = int(peak[1])
                event["cpu_s"] = sum(float(v) for v in re.findall(r"(?m)^(?:user|sys) ([\d.]+)",proc.stderr))
            else:
                peak = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)",proc.stderr)
                event["rss_bytes"] = int(peak[1])*1024
                event["cpu_s"] = sum(float(v) for v in re.findall(r"(?:User|System) time \(seconds\): ([\d.]+)",proc.stderr))
    except Exception as error:
        event["error"] = re.sub(r"/[^\s,']+", "<path>",str(error))[:1600]
    return event


def campaign(args):
    here=Path(__file__).resolve().parent
    sources={}
    if args.sources:
        for name in REAL:
            folder=args.sources/f"l4-pilot-{name}"
            meta=json.loads((folder/"native.json").read_bytes())
            if digest(folder/"rows.bin")!=meta["dump_sha256"]:
                raise ValueError("external dump changed")
            sources[name]=meta
    manifest=dict(schema="grammar-study-1",graphs=[*args.graphs,*sources],sources=sources,
                  layouts=args.layouts,turns=args.turns,rows=args.rows,exe_sha256=digest(args.exe),
                  harness_sha256=digest(Path(__file__)),compiler=args.compiler,
                  revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=here,text=True).strip(),
                  os=platform.system(),release=platform.release(),machine=platform.machine(),
                  conditions="shared host, one worker, in-memory, uncontrolled CPU and OS caches")
    failures=0
    with args.out.open("xb") as raw, gzip.GzipFile(filename="",mode="wb",fileobj=raw,mtime=0) as out:
        def save(item):
            out.write(json.dumps(item,separators=(",",":")).encode()+b"\n")
            out.flush()
        save(manifest)
        for graph,turn,variant in schedule(manifest):
            result=attempt(args,graph,variant)
            save(dict(key=[graph,turn,variant],**result))
            failures+=int("error" in result)
            print(graph,turn,variant,result.get("error","ok"),flush=True)
        save(dict(failures=failures,unchanged=digest(args.exe)==manifest["exe_sha256"]))
    return int(failures>0)


def summarize(path):
    with gzip.open(path,"rb") as records:
        manifest,*events,end=map(json.loads,records)
    if (manifest["schema"]!="grammar-study-1" or end!={"failures":0,"unchanged":True} or
            [tuple(e["key"]) for e in events]!=list(schedule(manifest)) or any(e.get("exit")!=0 or "error" in e for e in events)):
        raise ValueError("campaign failed, incomplete or out of order")
    groups=defaultdict(list)
    expected={}
    for e in events:
        graph,turn,variant=e["key"]
        answers={k:e["ops"][k]["sum"] for k in OPS}
        if expected.setdefault(graph,answers)!=answers or e["info"]["verified"]!=6:
            raise ValueError("cross-index answer mismatch")
        groups[graph,variant].append(e)
    result={"sha256":digest(path),"processes":len(events),"cases":{}}
    for (graph,variant),group in groups.items():
        h=group[0]["info"]
        n=h["n"]
        info={k:v for k,v in h.items() if k not in TIMES}
        if not all(all(e["info"][k]==v for k,v in info.items()) for e in group):
            raise ValueError("layout changed between starts")
        info["image_bytes"]=sum(h[k] for k in ("payload","navigation","replicas","framing"))
        info["index_bpt"]=round(info["image_bytes"]/n,5)
        if graph in REAL:
            src=manifest["sources"][graph]
            if n!=src["rows"]:
                raise ValueError("real graph changed")
            info["dictionary_bytes"]=src["dictionary_bytes"]
            info["with_dictionary_bpt"]=round((info["image_bytes"]+src["dictionary_bytes"])/n,5)
            info["native_total_bpt"]=round(src["native_bytes"]/n,5)
        else:
            for metric in TIMES:
                if metric not in h:
                    continue
                info[metric+"_ns"]=median(e["info"][metric] for e in group)
            if "rss_bytes" in group[0]:
                info["process_peak_bytes"]=max(e["rss_bytes"] for e in group)
                info["process_cpu_s"]=median(e["cpu_s"] for e in group)
        ops={}
        for name in OPS:
            values=[e["ops"][name] for e in group]
            counters={k:v for k,v in values[0].items() if k!="ns"}
            if not all(all(row[k]==v for k,v in counters.items()) for row in values):
                raise ValueError("work counters changed across starts")
            if graph not in REAL:
                times=sorted(t for row in values for t in row["ns"])
                counters["calls"]=len(times)
                counters["median_ns"]=median(times)
                if len(times)>=100:
                    counters.update({f"p{p}_ns":times[ceil(len(times)*p/100)-1] for p in (95,99)})
            ops[name]=counters
        result["cases"].setdefault(graph,{})[variant]=dict(info=info,ops=ops)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--exe",type=Path)
    parser.add_argument("--layouts",nargs="+",choices=LAYOUTS,default=DEFAULT)
    parser.add_argument("--graphs",nargs="+",choices=CASES+("shift","cuts","flip","comb","skew","singleton"),default=CASES)
    parser.add_argument("--turns",type=int,default=2)
    parser.add_argument("--rows",type=int,default=1_000_000)
    parser.add_argument("--sources",type=Path)
    parser.add_argument("--compiler",default="rustc 1.100.0 --edition=2021 -O")
    args=parser.parse_args()
    if args.exe:
        if len(set(args.graphs))!=len(args.graphs):
            parser.error("distinct graphs required")
        if args.turns<2 or args.turns%2 or len(set(args.layouts))!=len(args.layouts):
            parser.error("mirrored pairs and distinct variants required")
        return campaign(args)
    print(json.dumps(summarize(args.out),indent=2))
    return 0


if __name__=="__main__":
    sys.exit(main())
