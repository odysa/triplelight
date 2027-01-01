"""Construct 24 targeted star queries and independently enumerate each bag."""
import hashlib
import itertools
import json
from collections import defaultdict
from decimal import Decimal, getcontext
from fractions import Fraction
from pathlib import Path
import sys

getcontext().prec = 80
ARMS = (200, 1128, 5130, 1138)
CASES = {
    "wide": (3, "?x >= -30", lambda x,y,z: x >= -30),
    "band": (3, "10 <= ?x && ?x < 15", lambda x,y,z: 10 <= x < 15),
    "point": (3, "?x = 10", lambda x,y,z: x == 10),
    "other": (3, "?y = -15", lambda x,y,z: y == -15),
    "multi": (3, "?x > 10 && ?y < 0 && ?z >= 125 && ?z < 275",
              lambda x,y,z: x > 10 and y < 0 and 125 <= z < 275),
    "four": (4, "?x < 15 && ?y >= -15", lambda x,y,z: x < 15 and y >= -15),
    "empty": (3, "?x > 10 && ?x < 10", lambda x,y,z: x > 10 and x < 10),
    "full": (3, "", lambda x,y,z: True),
}


def queries():
    for name,(width,expr,_) in CASES.items():
        body = " ".join(f"?s <urn:p{p}> ?{v} ." for p,v in zip(ARMS[:width],"xyzw"))
        if expr:
            body += f" FILTER({expr})"
        for op in ("COUNT", "SUM", "AVG"):
            arg = "*" if op == "COUNT" else "?x"
            yield f"{name}-{op}", f"SELECT ({op}({arg}) AS ?n) WHERE {{ {body} }}"


def avg(total,n):
    if not n:
        return 0
    for scale in range(28,-1,-1):
        c = round(Fraction(total)*10**scale/n)
        if abs(c)<2**96:
            return Decimal(f"{c}e-{scale}")
    raise ValueError("average overflow")


def answers(sample):
    if hashlib.sha256(sample.read_bytes()).hexdigest() != "9a017ac7f45d605289ed8e3ed894e7cb3a2d6a9fd01712e2ed7ac9546ce634dd":
        raise ValueError("unexpected projection")
    values = {p:defaultdict(list) for p in ARMS}
    for line in sample.read_text().splitlines():
        p,s,_,text = line.split()
        if int(p) in values:
            values[int(p)][s].append(Decimal(text))
    refs = {}
    for name,(width,_,pred) in CASES.items():
        arms = [values[p] for p in ARMS[:width]]
        n,total = 0,Decimal(0)
        for s in set.intersection(*(set(a) for a in arms)):
            for row in itertools.product(*(a[s] for a in arms)):
                if pred(*row[:3]):
                    n += 1
                    total += row[0]
        refs[name+"-COUNT"] = ["integer",str(n)]
        datatype = "decimal" if n else "integer"
        refs[name+"-SUM"] = [datatype,str(total)]
        refs[name+"-AVG"] = [datatype,str(avg(total,n))]
    return refs


if __name__=="__main__":
    out = Path(sys.argv[2])
    (out/"queries.tsv").write_text("".join(f"{k}\t{q}\n" for k,q in queries()))
    (out/"expected.json").write_text(json.dumps(answers(Path(sys.argv[1])),indent=2)+"\n")
