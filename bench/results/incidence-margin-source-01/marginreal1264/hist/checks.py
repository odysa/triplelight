"""Reconcile ascending native predicate ordinals to an independently audited SEG traversal."""
from collections import Counter
from itertools import groupby
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import tiny

from sealed import digest, need, physical

ANS = "92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58"
AUDIT = "8012902923883ba85ce43f93417cea773c0718fb2e8ee3a22ab4324fce5c4e15"
HIST = "frame side degree count"
STATS = "frame n rows cols r_single c_single r_max c_max r_sq c_sq"
MOMENTS = STATS+" cursor_bytes"
CONTROL = STATS+" answer"


def tsv(row):
    return ("\t".join(map(str,row))+"\n").encode("ascii")


def line(raw):
    need(0<len(raw)<=512 and raw.endswith(b"\n") and b"\r" not in raw,"LF framing")
    return raw[:-1].decode("ascii").split("\t")


def fields(data):
    values = tuple(map(int,data))
    need(all(0<=x<1<<128 and str(x)==s for x,s in zip(values,data,strict=True)),
         "unsigned decimal")
    return values


def records(stream,header):
    need(stream.readline(513)==tsv(header.split()),"wrong header")
    for raw in iter(lambda:stream.readline(513),b""):
        row = line(raw)
        need(len(row)==len(header.split()),"record width")
        yield fields(row)


def references(answers,audit):
    need(digest(physical(answers))==ANS and digest(physical(audit))==AUDIT, "independent oracle")
    refs = []
    with answers.open("rb") as first,audit.open("rb") as second:
        counts = records(first,"predicate n g answer")
        work = records(second,"predicate subjects single_in single_out max_in max_out sum_in_sq sum_out_sq stripes")
        prev = -1
        for i, ((p,n,g,total),(q,m,ci,ri,cmax,rmax,csq,rsq,stripes)) in enumerate(zip(counts,work,strict=True)):
            need(prev<p==q<1<<64 and 1<=m<=n<=300_000_000 and 1<=g<=n and stripes>0,
                 "predicate alignment")
            need(max(rsq,csq)<=total<=n*n,"degree product")
            refs.append((i,n,m,g,ri,ci,rmax,cmax,rsq,csq,total))
            prev = p
    need(len(refs)==8604 and tuple(sum(r[j] for r in refs) for j in (1,2,3))==
         (1253567798,825288511,369686747), "registered margins")
    return refs


def stats(i,r,c):
    return (i,sum(d*m for d,m in r.items()),sum(r.values()),sum(c.values()),r.get(1,0),c.get(1,0),
            max(r),max(c),sum(d*d*m for d,m in r.items()),sum(d*d*m for d,m in c.items()))


def fixture():
    refs, expected = [], []
    for i,(p,mode,edges) in enumerate(tiny.source()):
        graph = set(edges)
        rows = Counter(s for s,o in graph)
        cols = Counter(o for s,o in graph)
        r,c = Counter(rows.values()),Counter(cols.values())
        expected.append((dict(sorted(r.items(),reverse=True)),dict(sorted(c.items(),reverse=True))))
        refs.append((*stats(i,r,c),sum(rows[s]*cols[o] for s,o in graph)))
    need(len(refs)==77 and sum(t[1] for t in refs)==5804,"fixture shape")
    return refs, expected


def hist_rows(stream):
    need(stream.readline(513)==tsv(HIST.split()),"histogram header")
    for raw in iter(lambda:stream.readline(513),b""):
        i,axis,d,v = line(raw)
        n,degree,count = fields((i,d,v))
        need(axis in ("R","C") and 0<degree<=300_000_000 and 0<count<=300_000_000,"bucket")
        yield n,axis,degree,count


def histogram(stream):
    for frame, entries in groupby(hist_rows(stream),key=lambda x:x[0]):
        margins = []
        for axis, buckets in groupby(entries,key=lambda x:x[1]):
            need(len(margins)<2 and axis=="RC"[len(margins)],"side order")
            previous = 1<<32
            counts = {}
            for i,side,d,m in buckets:
                need(d<previous and len(counts)<25000,"descending degrees")
                previous = d
                counts[d] = m
            margins.append(counts)
        need(len(margins)==2,"missing axis")
        yield frame,*margins


def feasible(r,c):
    # Concavity of slack on each constant row plateau reduces the required
    # Gale-Ryser checks to the plateau ends, including total mass.
    remaining = sum(c.values())
    columns = iter(reversed(c))
    degree = next(columns,None)
    top = short = k = 0
    for d,count in r.items():
        top += d*count
        k += count
        while degree is not None and degree<=k:
            short += degree*c[degree]
            remaining -= c[degree]
            degree = next(columns,None)
        need(top<=short+k*remaining,"negative slack")
    need(short==top and not remaining,"mass or width mismatch")


def reconcile(folder,refs,expected=None):
    total_buckets = 0
    peak = 0
    with (folder/"hist.tsv").open("rb") as hs, (folder/"moments.tsv").open("rb") as ms:
        for ref, (frame,r,c), actual in zip(refs,histogram(hs),records(ms,MOMENTS),strict=True):
            feasible(r,c)
            need(ref[:-1]==stats(frame,r,c)==actual[:-1] and 0<=actual[-1]<=16384,"margin proof")
            if expected is not None:
                need((r,c)==expected[frame],"tiny histogram")
            total_buckets += len(r)+len(c)
            peak = max(peak,len(r)+len(c))
    return dict(predicates=len(refs),triples=sum(r[1] for r in refs),
                buckets=total_buckets,peak_buckets=peak,rows=sum(r[2] for r in refs),
                columns=sum(r[3] for r in refs),answer=sum(r[-1] for r in refs))


def encode_control(refs):
    return tsv(CONTROL.split())+b"".join(tsv(row) for row in refs)
