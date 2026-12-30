"""Independent raw check of block formation and actual 2-by-3 witnesses.

Each two-row block of lengths 2,2 with three keys has exactly two feasible
completions. One membership occurs in both rows. The two remaining labels
can swap. Classify by comparing both ordered words and both row sums
directly, with no band, graph, or sorting theorem.
"""
from collections import Counter
from pathlib import Path
import csv
import hashlib
import json
import struct
import sys

PIN = "3833ff0d82803dac854f949a305a95b830aab65781a2f760eab09e5f7bf032a3"


def need(ok, message):
    if not ok:
        raise ValueError(message)


def triples(path):
    h=hashlib.sha256()
    with path.open("rb") as src:
        while data := src.read(24*32768):
            h.update(data)
            yield from struct.iter_unpack("<QQQ",data)
    need(h.hexdigest()==PIN,"raw source pin")


class Check:
    def __init__(self,p,counts):
        self.p=p
        self.counts=counts
        self.rows=self.slots=self.n=self.blocks=0
        self.pending=[]
        self.results=Counter()
        self.first={}

    def check_swap(self,a,b):
        if len(set(a+b))!=3:
            return
        self.results["tested"]+=1
        s1,s2=set(a),set(b)
        u,=s1-s2
        v,=s2-s1
        t,=s1&s2
        left=sorted([v,t])
        right=sorted([u,t])
        weight=lambda o: tuple(counter[o] for counter in self.counts)
        observed=[weight(o) for o in a+b]
        alternative=[weight(o) for o in left+right]
        if len(set(observed))==1:
            kind="uniform_mobile"
        elif observed==alternative:
            kind="mixed_mobile_exact"
        elif list(map(sum,zip(*observed[:2])))==list(map(sum,zip(*alternative[:2]))):
            kind="mixed_mobile_displaced"
        else:
            kind="mixed_mobile_different"
        self.results[kind]+=1
        if kind not in self.first:
            keys=sorted([u,v,t])
            self.first[kind]=dict(start=self.slots,weights=[weight(k) for k in keys],
                original=[keys.index(o) for o in a+b],alternative=[keys.index(o) for o in left+right])

    def flush(self):
        if not self.n:
            return
        if self.n==4 and len(self.pending)==2 and len(self.pending[0])==2:
            self.check_swap(*self.pending)
        self.slots+=self.n
        self.blocks+=1
        self.pending=[]
        self.n=0

    def row(self,objects):
        self.rows+=1
        q=len(objects)
        if self.n and (q>=4 or abs(4-self.n)<=abs(4-self.n-q)):
            self.flush()
        self.pending.append(objects)
        self.n+=q
        if self.n>=4:
            self.flush()

    def verify(self,table):
        self.flush()
        row=table["all"]
        for k in ["slots","blocks","rows"]:
            need(int(row[k])==getattr(self,k), "partition mismatch")
        for k in self.first:
            need(0<self.results[k]<=int(table[k]["blocks"]), "impossible witness count")
            need(4*self.results[k]<=int(table[k]["slots"]), "impossible witness width")
        need("mixed_mobile_exact" in self.first and "mixed_mobile_displaced" in self.first,
             "missing examples")
        return dict(blocks=self.blocks,rows=self.rows,slots=self.slots,subset=self.results,
                    witnesses=self.first)


def audit(raw,census):
    counts={106:Counter(),279:Counter()}
    for s,p,o in triples(raw):
        counts[p][o]+=1
    checks={p:Check(p,list(counts.values())) for p in counts}
    prev=(-1,-1)
    objects=[]
    for s,p,o in triples(raw):
        if (s,p)!=prev:
            if objects:
                checks[prev[1]].row(objects)
            objects=[]
            prev=(s,p)
        objects.append(o)
    checks[prev[1]].row(objects)
    with census.open(encoding="ascii") as f:
        rows=list(csv.DictReader(f,delimiter="\t"))
    out={}
    for p,check in checks.items():
        t={r["kind"]:r for r in rows if int(r["outer"])==p and r["profile"]=="both" and r["target"]=="4"}
        out[p]=check.verify(t)
    return dict(sha256=PIN,ordered_joint=out)


if __name__=="__main__":
    print(json.dumps(audit(Path(sys.argv[1]),Path(sys.argv[2])),sort_keys=True,indent=2))
