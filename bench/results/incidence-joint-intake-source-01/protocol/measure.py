"""Replay the inherited Darwin sampler without importing its parser."""
import math

from identity import BYTES, DICT_B
from spec import DEADLINE, FLOOR, MEMORY, MAX_GAP, JOINT_B, STAT_B, capacity
from strict import MiB, check, load, read

ROLES = ("dictionary","producer","writer","importer")
KINDS = ("dictionary","codes","staged","image","metadata","joint","stats","other")
COLUMNS = ("elapsed_ns","rss_sum_B","logical_B","allocated_B","free_B",
           *(k+"_rss_B" for k in ROLES),
           *(name+"_"+kind for name in KINDS for kind in ("logical_B","allocated_B")))


def number(x):
    return type(x) is int and 0<=x<2**64


def limit(arm,stats):
    check((arm=="A" and stats==0) or (arm=="B" and 0<stats<=STAT_B),"stats size")
    return dict(dictionary=DICT_B, codes=0, image=BYTES, metadata=692, staged=0, other=0,
                joint=JOINT_B if arm=="B" else 0, stats=stats)


def trace(data,arm,stats,duration):
    terminal = limit(arm,stats)
    raw = data.decode("ascii").split("\n")
    check(len(raw)>=4 and raw.pop()=="" and raw.pop(0)=="\t".join(COLUMNS),"sample header or coverage")
    elapsed = gap = 0
    maximum = {}
    low = 2**64
    roles = {"producer","writer","importer"}
    observed = set()
    overlap = 0
    for line in raw:
        tokens = line.split("\t")
        check(all(s and len(s)<=20 and s.isdecimal() and s==str(int(s)) for s in tokens),"sample encoding")
        row = dict(zip(COLUMNS,map(int,tokens),strict=True))
        check(all(number(v) for v in row.values()),"sample range")
        time = row.pop("elapsed_ns")
        check(elapsed<time<=duration,"non-monotone sample")
        gap = max(gap,time-elapsed)
        elapsed = time
        low = min(low,row.pop("free_B"))
        live = {k for k in ROLES if row[k+"_rss_B"]}
        observed.update(live)
        if live==roles:
            overlap += 1
        check(live<=roles and all(row[k+"_rss_B"]%1024==0 for k in ROLES)
              and row["rss_sum_B"]==sum(row[k+"_rss_B"] for k in ROLES)
              and row["rss_sum_B"]<MEMORY and low>=FLOOR,"RSS, role or free-space threshold")
        for unit in ("logical_B","allocated_B"):
            check(row[unit]==sum(row[k+"_"+unit] for k in KINDS),"inode partition")
            if unit=="allocated_B":
                check(all(row[k+"_allocated_B"]%512==0 for k in KINDS),"allocation unit")
            check(row["codes_"+unit]==0,"map spill")
            if arm=="A":
                check(not row["joint_"+unit] and not row["stats_"+unit],"control extra")
            row["scratch_"+unit] = row["other_"+unit]+row["codes_"+unit]
            row["transient_"+unit] = row["scratch_"+unit]+row["staged_"+unit]
            row["writer_"+unit] = sum(row[k+"_"+unit] for k in ("staged","image","joint","stats"))
        check(all(row[k+"_logical_B"]<=terminal[k] for k in ("dictionary","image","joint","stats"))
              and row["writer_logical_B"]<=BYTES+terminal["joint"]+stats
              and row["logical_B"]<=capacity(arm),"stage capacity")
        for k,v in row.items():
            maximum[k] = max(maximum.get(k,0),v)
    gap = max(gap,duration-elapsed)
    check(observed==roles and overlap>0 and not live and gap<=MAX_GAP,"incomplete monitoring")
    check(all(row[k+"_logical_B"]==v for k,v in terminal.items()),"terminal inventory")
    return dict(samples=len(raw),whole_role_samples=overlap,maximum_gap_ns=gap,min_free_B=low,
                peaks=maximum,final_allocated_B=row["allocated_B"])


def timeline(folder,arm,stats):
    wall = load(folder/"construction.json")["wall_ns"]
    check(number(wall) and 0<wall<=DEADLINE,"invalid construction time")
    endpoint = phases_ns = 0
    phases = {}
    for label in ("build",):
        r = load(folder/(label+".json"))
        begin,duration = r["begin_ns"],r["elapsed_ns"]
        check(r["complete"] is True and number(begin) and number(duration)
              and endpoint<=begin<begin+duration<=wall,"invalid phase interval")
        endpoint = begin+duration
        phases_ns += duration
        check(set(r["usage"])=={"writer","producer"},"role set")
        for proc in r["usage"].values():
            check(number(proc["exit"]) and proc["exit"]==0 and number(proc["rss_B"])
                  and 0<proc["rss_B"]<MEMORY and number(proc["done_ns"])
                  and 0<proc["done_ns"]<=duration,"exit or wait4 peak")
            for k in ("user_s","sys_s"):
                check(type(proc[k]) in (int,float) and math.isfinite(proc[k]) and proc[k]>=0,"CPU time")
        sample = trace(read(folder/(label+".tsv"),limit=32*MiB),arm,stats,duration)
        phases[label] = r|sample
    maxima = {k:max(t["peaks"][k] for t in phases.values()) for k in phases["build"]["peaks"]}
    waits = {k:v["rss_B"] for phase in phases.values() for k,v in phase["usage"].items()}
    return dict(wall_ns=wall,outside_phases_ns=wall-phases_ns,phases=phases,peaks=maxima,
                wait4_maxrss_B=waits,minimum_free_B=min(t["min_free_B"] for t in phases.values()))
