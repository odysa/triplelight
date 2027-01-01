"""Recheck all process groups and print paired comparisons in microseconds."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys
import tempfile
from zipfile import ZipFile

from check import ROOT, require, verify
from workload import queries, answers
from pairs import compare, selective, specialize


def replay(base, refs):
    terms = {}
    paired = {}
    for group in ("run1", "final1", "merge1", "merge2", "final2"):
        folder = base/group
        if group.startswith("merge"):
            modes = ("split",)
        elif group == "run1":
            modes = ("arena", "inline", "split")
        else:
            modes = ("arena", "inline", "residual", "split")
        times, route, peak = verify(folder, refs, modes, terms)
        for mode in modes:
            rss, = [int(line.split()[0]) for line in (folder/f"{mode}.txt").read_text().splitlines()
                    if "maximum resident set size" in line]
            require(rss > 0, (group, mode))
            builds = {int(line.split("\t")[5]) for line in (folder/f"{mode}.tsv").read_text().splitlines()}
            build, = builds
            print(group, mode, "build_us", build, "rss_bytes", rss)
        print(group, Counter(route.values()), "peak_ledger", max(peak.values()))
        for key in refs:
            expected = "numeric-star-merge"
            if group == "run1" and key == "full-COUNT":
                expected = "ordinary"
            if group.startswith("final") and selective(key):
                expected = "numeric-star-seek"
            require(route[key] == expected, (group, key, route[key], expected))
        if group != "run1":
            for mode, rows in times.items():
                name = "merge" if group.startswith("merge") else mode
                for key, values in rows.items():
                    paired.setdefault((key,name), []).extend(values)
    order = ("arena", "inline", "residual", "merge", "split")
    print("query", *order)
    for key in refs:
        print(key, *(round(median(paired[key,m])/1000,2) for m in order))
    for mode in order:
        ns = [v for key in refs for v in paired[key,mode]]
        require(len(ns) == len(refs)*8, mode)
        ratios = [median(paired[k,mode])/median(paired[k,"split"]) for k in refs]
        print(mode, "q/s", round(len(ns)*1e9/sum(ns),2),
              "median ratio", round(median(ratios),3),
              "split slower", [k for k,r in zip(refs,ratios) if r < 1])


    compare(base, refs, terms)
    specialize(base, refs, terms)

if __name__ == "__main__":
    refs = json.loads((ROOT/"expected.json").read_text())
    require(list(refs) == [k for k,_ in queries()], "case coverage")
    require((ROOT/"queries.tsv").read_text()=="".join(f"{k}\t{q}\n" for k,q in queries()), "queries")
    if len(sys.argv)>1:
        require(refs == answers(Path(sys.argv[1])), "independent enumeration")
    with tempfile.TemporaryDirectory() as tmp, ZipFile(ROOT/"raw.zip") as z:
        z.extractall(tmp)
        replay(Path(tmp), refs)
