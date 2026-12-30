"""Boundary probes for 64-bit totals, sparse masses and integer endpoints.

Enumerate all realizations of specified tiny margins. Only these tests avoid
expanding each realization's product. Check requests on both sides of all
prefix boundaries. Full expansion on the exhaustive small domain is in oracle.py.
"""
from bisect import bisect_right
from hashlib import sha256
from itertools import accumulate, combinations, product
import json
from pathlib import Path
import subprocess
import sys


def sample(d, c, pair):
    m = len(c)
    choices = (combinations(range(m), k) for k in d)
    words = []
    for rs in product(*choices):
        word = sum(rs, ())
        if [word.count(g) for g in range(m)] == c:
            words.append(word)
    if not words:
        raise ValueError("infeasible test")
    req = [len(d), len(c), *d]
    for v, w0, w1 in zip(c, *pair, strict=True):
        req.extend([v, w0, w1])
    first = {w[0] for w in words}
    slots = [list({w[i] for w in words}) for i in range(sum(d))]
    cells = [[g[0] if len(g) == 1 else "-"] for g in slots]
    expected = []
    totals = []
    for p, w in enumerate(pair):
        sums = [list(accumulate((w[g] for g in word), initial=0)) for word in words]
        total = sums[0][-1]
        totals.append(total)
        for i, support in enumerate(slots):
            pre = {v[i] for v in sums}
            if len(pre) == 1:
                cells[i].extend([min(pre), min(w[g] for g in support)])
            else:
                cells[i].extend(["-", 0])
        ranks = {z+a for v in sums for z in v for a in [-1,0,1] if z+a >= 0}
        ranks.update([2**32-1, 2**32, 2**32+1, 2**63-1, 2**64-1])
        for k in sorted(ranks):
            req.extend([p,k])
            if k >= total:
                expected.append("end")
                continue
            images = set()
            for v in sums:
                x = bisect_right(v,k)-1
                images.add((x,k-v[x]))
            result = "?"
            if len(images) == 1:
                x, j = images.pop()
                result = f"{x},{j},{cells[x][0]}"
            expected.append(result)
    answer = totals + [len(first), min(first)] + sum(cells, []) + expected
    return (" ".join(map(str,req))+"\n",
            " ".join(map(str,answer))+"\n",
            dict(rows=d,counts=c,totals=totals,ranks=len(expected),realizations=len(words)))


def edge_cases():
    a = 300_000_000
    return [
        sample([5]*4,[4]*5,[[a]*5,[0]*5]),
        sample([4,5,4,4,4],[4,4,4,4,5],[[a,a-1,a-2,a-3,a-4],[0,0,0,0,a]]),
        sample([1,1,1,2,3],[2,2,2,2],[[a-1,1,0,a],[2,a,a,1]]),
        sample([1,4,2,3],[4,2,2,2],[[0,0,a,0],[1,a,a,a-1]]),
        sample([1,1],[1,1],[[0,a],[a-1,a]]),
    ]


def verify(binary):
    checks = edge_cases()
    sent = "".join(case[0] for case in checks)
    expected = "".join(case[1] for case in checks)
    proc = subprocess.run([binary,"tiny"],input=sent,text=True,stdout=subprocess.PIPE,check=True)
    if proc.stdout!=expected:
        raise ValueError(dict(expected=expected,observed=proc.stdout))
    return dict(sha256=sha256(expected.encode("ascii")).hexdigest(), cases=[c[2] for c in checks])


if __name__=="__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve(strict=True)),indent=2,sort_keys=True))
