"""Check embedded grouped counts and the independent HDT reference."""
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
KEYS = ("multiple_bgps/151", "multiple_bgps/435", "multiple_bgps/144")


def read(name):
    with (ROOT/name).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def require(ok, row):
    if not ok:
        raise ValueError(row)


def measures(log, mode):
    dense = ('106','31','6468378','8531447','4460243','9057579')
    sparse = ('19','625','2794107','2807145','92420','236951')
    expect = {'off': [], 'thin': [sparse], 'lift': [dense, sparse]}
    path = r'http://www\.wikidata\.org/prop/direct/P(\d+) '
    builds = re.findall('^measure '+path+path+
                        r'rows=(\d+) edges=(\d+) exceptions=(\d+) bytes=(\d+) ns=(\d+)$',
                        log, re.M)
    require([b[:-1] for b in builds] == expect[mode.split('-')[1]], mode)
    require(log.count('measure ') == len(builds), mode)
    active = log.count('bridge_corrections active')
    hits = []
    pending = False
    for line in log.splitlines():
        if line == "bridge_corrections active":
            require(not pending, mode)
            pending = True
        elif line.startswith("decode ") and pending:
            hits.append(line.split()[1])
            pending = False
    wanted = {"off": (), "thin": KEYS[1:], "lift": KEYS}[mode.split("-")[1]]
    require(not pending and len(hits) == active, mode)
    require(sorted(hits) == sorted(wanted * (3 if mode.startswith("decode") else 1)), mode)
    print(mode, "hits", active, "build seconds", sum(int(b[-1]) for b in builds)/1e9)

audit = [row for row in read("../embedded-star-groups-03/pivot1646.tsv")
         if row["panel"]=="audit" and row["state"]=="ok"]
refs = {r["key"]: r["answer"] for r in audit}
require(len(refs)==len(audit)==29, "case coverage")
modes = ("decode-off-1024","decode-thin-1024","decode-lift-1024")
results = {m:{} for m in modes}
positions = {}


def verify(label, start, trials):
    records = read(label+".tsv")
    require(len(records)==87*trials, label)
    for i,r in enumerate(records):
        t, index = divmod(i,87)
        query, pos = divmod(index,3)
        k,m = r["key"],r["mode"]
        require(k==audit[query]["key"] and m==modes[(query+pos+t+start)%3], r)
        require(int(r["trial"])==t and int(r["pos"])==pos and int(r["ns"])>0, r)
        require(0<=int(r["peak"])<=1<<20 and int(r["spill"])==0, r)
        positions.setdefault((k,m),[]).append(pos)
        results[m][start+t,k]=r
    for mode in modes:
        rows = [r for r in records if r["mode"]==mode]
        log = (ROOT/f"{label}{mode}.err").read_text()
        measures(log,mode)
        require("sha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557" in log, mode)
        require("edges=1253567798" in log and "predicates=8604" in log, mode)
        rss, = re.findall(r"(\d+)  maximum resident set size", log)
        delivery = re.findall(r"^decode (\S+) (\d+) ",log,re.M)
        require(len(rows)==len(delivery),mode)
        errors = iter(re.findall(r"^(\S+) (.+) partial=(\d+)$",log,re.M))
        for r,(key,delivered) in zip(rows,delivery):
            require(key==r["key"],r)
            if r["state"]=="ok":
                require(r["answer"]==refs[key] and delivered==r["answer"].partition(":")[0],r)
            else:
                require(r["state"]=="error" and r["answer"]=="-", r)
                k,reason,n = next(errors)
                require((k,n)==(key,delivered), r)
                print(label,r["trial"],mode,key,reason,"partial",delivered)
        require(next(errors,None) is None,mode)
        print(label,mode,"peak",max(int(r["peak"]) for r in rows),"rss",rss)


verify("panel",0,3)
require(len(positions)==87 and all(sorted(p)==[0,1,2] for p in positions.values()),"order")
for runs in [(0,), (1,), (2,), (0,1,2)]:
    done = {m:{k for k,r in rows.items() if k[0] in runs and r["state"]=="ok"}
            for m,rows in results.items()}
    common = set.intersection(*done.values())
    for m,rows in results.items():
        elapsed = sum(int(r["ns"]) for k,r in rows.items() if k[0] in runs)/1e9
        shared = sum(int(rows[k]["ns"]) for k in common)/1e9
        print(runs,m,len(done[m]),round(elapsed,3),round(len(done[m])/elapsed,3),
              "common",len(common),round(shared,4),"lost",sorted(done[modes[0]]-done[m]),
              "gained",sorted(done[m]-done[modes[0]]))
for key in refs:
    print(key, *[[round(int(results[m][i,key]["ns"])/1e6,2)
                  if results[m][i,key]["state"]=="ok" else "failed" for i in range(3)]
                 for m in modes])

reference = dict(line.split() for line in
                 (ROOT/'../embedded-star-groups-01/decoded.sha256').read_text().splitlines())
for label in ['audit','review','confirmed']:
    rows = read(label+'.tsv')
    require(tuple(r['key'] for r in rows)==KEYS, label)
    for row in rows:
        require(row['state']=='ok' and row['answer']==refs[row['key']], row)
    hashes = (ROOT/(label+'-sha.log')).read_text().splitlines()
    require(hashes == [k.split('/')[1]+' '+reference[k] for k in KEYS], label)
    log = (ROOT/(label+'audit-lift-1024.err')).read_text()
    measures(log,'audit-lift-1024')
    require(log.count('bridge_corrections active')==3, label)

for mode, records in results.items():
    log = (ROOT/f'panel{mode}.err').read_text()
    startup = sum(int(ns) for ns in re.findall(r'^measure .* ns=(\d+)$', log, re.M))
    elapsed = sum(int(r['ns']) for r in records.values())
    completed = sum(r['state']=='ok' for r in records.values())
    print(mode, 'q/s including measure builds', round(1e9*completed/(elapsed+startup),3))
    for key in KEYS:
        info = [(int(n),int(d)) for n,d in re.findall(
            rf'^decode {key} (\d+) (\d+) ',log,re.M)]
        require(len(info)==3, key)
        print(mode, key, 'rows and decoder ns', info)
