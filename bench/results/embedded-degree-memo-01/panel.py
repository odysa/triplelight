"""Verify all timed attempts, including failures, on the derived grouped panel."""
from check import ROOT, read, require
import re

audit = [row for row in read("../embedded-star-groups-03/pivot1646.tsv")
         if row["panel"]=="audit" and row["state"]=="ok"]
refs = {r["key"]: r["answer"] for r in audit}
require(len(refs)==len(audit)==29, "case coverage")
modes = ("decode-full-1024","decode-tiny-1024","decode-medium-1024")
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


verify("panel",0,1)
verify("rotated",1,2)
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
