"""Offline audit. Public replay needs only Python and small text receipts."""
from pathlib import Path
import argparse
import csv
import gzip
import json
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from archive import (c, digest, E, INPUTS, MASK, PHASES, SRC, encode, manifest, need, normalized, parse,
                     projected, small, sources, split)

USAGE = {"map":["dictionary"], "build":["producer","writer"], "inspect":["check"],
         **{o:["scan-"+o,"digest-"+o] for o in ("PSO","POS")}}
COLUMNS = ("rows","memberships_s","memberships_o","bytes_s","bytes_o",
           "navigation_s","navigation_o","offset","length")
PROJECTION = "b227ccb4995f324200bf93ec579b52e057b61af0355aff16014ddbad7013ec40"
V5 = {"MANIFEST":170,"dictionary.unified":c.DICT,"osp":5230626183,
      "pos":4723253938,"pso":5695211725,"spo":7716328826}


def phase(raw,name):
    rec = parse(raw[name+".json"])
    need(rec["complete"] is True and set(rec["usage"])==set(USAGE[name]), "process roster")
    elapsed,usage = rec["elapsed_ns"],rec["usage"]
    peaks = []
    for child in usage.values():
        need(child["exit"]==0 and 0<child["done_ns"]<=elapsed and child["rss_B"]>0
             and child["sys_s"]>=0 and child["user_s"]>=0, "child status or clock")
        peaks.append(child["rss_B"])
    lines = raw[name+".tsv"].decode().splitlines()
    need(lines[0]=="elapsed_ns\trss_sum_B\tlogical_B\tallocated_B\tfree_B","trace schema")
    points = [tuple(map(int,line.split("\t"))) for line in lines[1:]]
    need(0<len(points)<=rec["samples"] and 0<points[0][0]<=points[-1][0]<elapsed,"trace length")
    need(all(y[0]-x[0]>=10**9 for x,y in zip(points,points[1:])),"trace clock")
    high = rec["sampled_max_B"]
    need(len(high)==3 and 0<high[0]<(17<<30) and high[1]<=c.PAYLOAD+(12<<20)
         and rec["minfree_B"]>=16<<30,"acquisition bounds")
    for t,rss,logical,allocated,free in points:
        need(0<=rss<=high[0] and 0<=logical<=high[1] and 0<=allocated<=high[2]
             and free>=rec["minfree_B"],"trace conflicts with faster observer")
    # Final inventory counts even when a process finished between two polls.
    need(high[1]>=(c.DICT+c.CODES if name=="map" else c.PAYLOAD)+692, "inventory")
    return dict(elapsed_ns=elapsed, samples=rec["samples"], trace_rows=len(points),
                trace_max_rss_B=max(row[1] for row in points), sampled_rss_B=high[0],
                wait4_max_child_B=max(peaks),wait4_sum_child_B=sum(peaks),
                sampled_worktree_logical_B=high[1], sampled_worktree_allocated_B=high[2])


def map_check(raw):
    plan = parse(raw["plan.json"])
    c.verify_fixed(plan,dict(n=c.N,source_bytes=c.source["hdt_bytes"],
        expected_hdt=c.source["hdt_sha256"],expected_image=c.whole["stock_seg_sha256"],
        env_threads=1,bits=9,mib=6144,sysname="darwin",hz=10**9),"platform or input")
    c.dictionary_log(raw["dictionary.stdout"],raw["dictionary.stderr"])
    return phase(raw,"map")


def analyze(raw):
    plan = parse(raw["plan.json"])
    need(plan["inputs"]==INPUTS and plan["program"]==digest(small(SRC/"acquire.py")),"protocol")
    metrics = {"map":map_check(raw), **{key:phase(raw,key) for key in PHASES[1:]}}
    d = c.dictionary(raw["codes.json"])
    p = c.numeric(raw["producer.stderr"],raw["codes.json"])
    pre = parse(raw["producer.stderr"].splitlines()[0])
    need(not raw["writer.stdout"], "unexpected writer data")
    for tag,kind,name in (("writer","build","build"),("check","check","inspect"),
                           ("scan-PSO","read","PSO"),("scan-POS","read","POS")):
        data = raw[tag+".stderr"]
        c.image(data,kind,name if kind=="read" else "-")
        need(parse(data)["elapsed_ns"]<=metrics[name]["elapsed_ns"], "internal writer clock")
        if kind=="read":
            c.stream(raw["digest-"+name+".stdout"],name)
            need(not raw["digest-"+name+".stderr"],"stream error")
    need(pre["preflight_ns"]+p["wall_ns"]<=metrics["build"]["elapsed_ns"],"producer clock")
    groups = parse(raw["groups.json"])
    need(groups==[[0,1749,411765094],[1749,2439,407384396],[2439,8604,434418308]] and
         sum(g[2] for g in groups)==c.N and max(g[2] for g in groups)==p["slab_rows"],"scatter partitions")
    build,end = map(parse,(raw["construction.json"],raw["finish.json"]))
    artifacts = {"codes.u64le":dict(size=c.CODES,sha256=d["codes_sha256"]),
                 "dictionary.unified":dict(size=c.DICT,sha256=d["dictionary_sha256"]),
                 "image.seg":dict(size=c.SEG,sha256=c.whole["stock_seg_sha256"])}
    need(encode(build["artifacts"])==encode(artifacts) and build["rows"]==c.N,"artifacts")
    records = {k:parse(raw[k+".json"]) for k in PHASES}
    need(encode(build["phases"])==encode({k:records[k] for k in PHASES[:2]}) and
         encode(end["records"])==encode(records),"different phase receipts")
    wall,overall = build["wall_ns"],end["end_to_end_ns"]
    def stop(k):
        return records[k]["begin_ns"]+records[k]["elapsed_ns"]
    need(all(stop(x)<=records[y]["begin_ns"] for x,y in zip(PHASES,PHASES[1:])),"overlap")
    start = records["map"]["begin_ns"]
    need(wall==end["construction_ns"] and stop("build")-start<=wall<=records["inspect"]["begin_ns"]
         and overall>=stop("POS")-start and overall>wall, "wall clock boundaries")
    def high(col):
        return max(metrics[x][col] for x in ("map","build"))
    need(high("wait4_sum_child_B")==build["upper_sum_child_rss_B"],"maximum child bound")
    v5 = sum(V5.values())
    return dict(rows=c.N,phases=metrics,
        construction=dict(wall_ns=wall,triples_per_second=round(c.N*1e9/wall,3),
                          outside_phases_ns=wall-sum(metrics[x]["elapsed_ns"] for x in ("map","build")),
                          sampled_rss_sum_B=high("sampled_rss_B"),
                          wait4_largest_child_B=high("wait4_max_child_B"),
                          wait4_upper_sum_B=high("wait4_sum_child_B")),
        postbuild_ns=overall-wall,through_validation_ns=overall,
        space=dict(graph_B=c.SEG,dictionary_B=c.DICT,retained_B=c.RETAINED,
                   retained_B_per_triple=round(c.RETAINED/c.N,9),
                   map_B=c.CODES,map_receipt_B=len(raw["codes.json"]),
                   sampled_worktree_high_B=high("sampled_worktree_logical_B"),
                   sampled_allocated_high_B=high("sampled_worktree_allocated_B"),
                   v5_including_manifest_B=v5,retained_saving_B=v5-c.RETAINED,
                   retained_saving_percent=round(100*(v5-c.RETAINED)/v5,6)),
        streams={o:parse(raw["digest-"+o+".stdout"]) for o in ("PSO","POS")})


def compare(results):
    # Match current published controls independently of the archived prepublication manifest.
    graph = results/"incidence-billion-01"
    source = parse(c.pinned(results/"vldb-wave48/import.json",
                            c.pins["source_sha256"]["bench/results/vldb-wave48/import.json"]))
    need(source["source_sha256"]==c.source["hdt_sha256"] and source["triples"]==c.N
         and source["files_bytes"]==V5 and source["build"]["wall_s"]==2169.78,"external import")
    pins = parse(c.pinned(graph/"pins.json","0adc33d67cc4dd6a7e860e064513cf41a2a92078f41349557b0245bb23ddb2f5"))
    need(pins["whole"]["image"]==c.whole["stock_seg_sha256"] and
         pins["whole"]["streams"]=={o:c.whole[o.lower()+"_sha256"] for o in ("PSO","POS")} and
         pins["whole"]["wall_ms"]["encode"]==317320 and
         pins["evidence"]["segment_source"]==digest(small(SRC/"rect.sha256")),"prior conversion")
    feed = parse(c.pinned(graph/"feed/graph.json",c.pins["independent_v5_receipts_sha256"]["feed/graph.json"]))
    need({k:v["size"] for k,v in feed["files"].items()}==V5 and
         feed["files"]["dictionary.unified"]["sha256"]==c.source["dictionary_sha256"],"independent dictionary")
    data = c.pinned(graph/"data/whole.csv.gz","6a12cb6faa267e3e8a1a090869578a75161a62f5d18859cb5562bb6caed1a214")
    rows = [[int(r[k]) for k in COLUMNS] for r in csv.DictReader(gzip.decompress(data).decode().splitlines())]
    need(normalized(rows)==PROJECTION and c.forecast([r[0] for r in rows])[0]==c.PARTITION,
         "predicate layout mismatch")


def replay(archive):
    sources(archive)
    need(archive["ordinal_directory_sha256"]==PROJECTION,"directory projection")
    first = map_check(split(archive,"first"))
    return dict(failed_attempt=dict(map_phase=first,exit=1,gate=archive["first_error"]),
                accepted=analyze(split(archive,"second")))


def fresh(run):
    expected = set(split(parse(small(E/"observations.json")),"second"))
    path = run/"record"
    need(set(item.name for item in path.iterdir())==expected|MASK,"fresh coverage")
    need(small(run/"build.rc")==b"0\n","driver exit")
    raw = {k:small(path/k) for k in expected}
    programs = parse(raw["plan.json"])["programs"]
    listing = manifest(c.pinned(run/"bin/SHA256SUMS",programs["SHA256SUMS"]))
    need(all(listing[k]==programs[k] for k in ("rect","triplelight-import-hdt","hdt-pso")),
         "rebuild program pins")
    need(projected(small(path/"check.stdout"),parse(small(path/"predicates.json")),raw["groups.json"])==PROJECTION,
         "fresh directory")
    return analyze(raw)


if __name__=="__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--references",type=Path,help="bench/results root")
    cli.add_argument("--fresh",type=Path,help="new Mac result, supplied by the caller")
    args = cli.parse_args()
    out = replay(parse(small(E/"observations.json")))
    if args.references:
        compare(args.references)
    if args.fresh:
        out = fresh(args.fresh)
    print(json.dumps(out,sort_keys=True,indent=2))
