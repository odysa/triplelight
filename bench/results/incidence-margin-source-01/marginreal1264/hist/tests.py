"""Exhaustive small margins, canonical stream checks and negative fixtures."""
from collections import Counter
from io import BytesIO
from itertools import combinations_with_replacement
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import checks
from sealed import need


def reject(f,*params):
    try:
        f(*params)
    except ValueError:
        return
    raise ValueError("invalid case accepted")


def possible(m,n):
    return [tuple(reversed(v)) for v in combinations_with_replacement(range(1,n+1),m)]


def graphical():
    tests = 0
    for m,n in ((2,3),(3,3),(3,4)):
        allowed = set()
        for mask in range(1<<(m*n)):
            columns = [0]*n
            rows = [0]*m
            for i in range(m*n):
                rows[i//n] += (mask>>i)&1
                columns[i%n] += (mask>>i)&1
            if min(rows) and min(columns):
                allowed.add((tuple(sorted(rows,reverse=True)),tuple(sorted(columns,reverse=True))))
        for r in possible(m,n):
            for c in possible(n,m):
                tests += 1
                try:
                    checks.feasible(Counter(r),Counter(c))
                    ok = True
                except ValueError:
                    ok = False
                need(ok==((r,c) in allowed),"feasibility")
    return tests


def parse(raw):
    return list(checks.histogram(BytesIO(raw)))


if __name__=="__main__":
    head = checks.tsv(checks.HIST.split())
    valid = head+b"0\tR\t2\t1\n0\tR\t1\t2\n0\tC\t2\t2\n"
    need(parse(valid)==[(0,{2:1,1:2},{2:2})],"fixture decode")
    for failure in (valid[:-1],valid.replace(b"\t2\t",b"\t02\t"),
                    valid.replace(b"\t1\t",b"\t2\t"),valid.replace(b"C",b"S"),
                    valid.replace(b"\t1\t",b"\t0\t"),valid.replace(b"\n",b"\r\n")):
        reject(parse,failure)
    refs, margins = checks.fixture()
    for row,(r,c) in zip(refs,margins,strict=True):
        checks.feasible(r,c)
        need(row[:-1]==checks.stats(row[0],r,c),"fixture moments")
    print("tiny predicates",len(refs),"margin pairs",graphical(),"bad streams",6)
