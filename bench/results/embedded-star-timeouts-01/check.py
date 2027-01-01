"""Cross-check complete ID bags and retain the original timeout outcomes."""
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
PANEL = "../embedded-star-groups-03/pivot1646.tsv"
KEYS = {f"multiple_bgps/{i}" for i in (151,435,144)}


def rows(file):
    with (ROOT/file).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


old = [r for r in rows(PANEL) if r["key"] in KEYS]
refs = {r["key"]:r["answer"] for r in old if r["panel"]=="audit" and r["state"]=="ok"}
timeouts = {r["key"] for r in old if r["panel"]=="full" and r["mode"]=="decode-chunk-1024"
            and r["state"]=="timeout" and r["answer"]=="-"}
check(timeouts==refs.keys()==KEYS, "prior panel")
for file, modes in [("duration.tsv", ["ids-chunk-1024","decode-chunk-1024"]), ("profile.tsv",["ids"])]:
    pending = {(k,m) for k in KEYS for m in modes}
    for r in rows(file):
        k,m = r["key"],r["mode"]
        pending.remove((k,m))
        check(r["answer"]==refs[k] and r["state"]=="ok", r)
        check(2_000_000_000<int(r["ns"])<60_000_000_000 and 0<int(r["peak"])<=1<<20 and int(r["spill"])==0,r)
        if file=="duration.tsv":
            log = (ROOT/f"duration{m}.err").read_text()
            check("edges=1253567798" in log and "predicates=8604" in log, m)
            (n,d), = re.findall(r"^decode "+re.escape(k)+r" (\d+) (\d+) ",log,re.M)
            check(n==refs[k].partition(":")[0] and (int(d)>0)==m.startswith("decode"),r)
            rss, = re.findall(r"(\d+)  maximum resident set size",log)
            print(k,m,round(int(r["ns"])/1e9,3),round(int(d)/1e9,3),int(rss))
    check(not pending, pending)

for k in KEYS:
    group = [r for r in rows("samples.tsv") if k.endswith("/"+r["case"])]
    check([int(r["rank"]) for r in group]==list(range(1,13)), k)
    values = [int(r["samples"]) for r in group]
    check(values==sorted(values,reverse=True) and min(values)>0,k)
    print(k,group[0]["leaf"],values[0])
