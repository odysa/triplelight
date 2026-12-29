"""Deterministic small proof checks. No timing or external services."""

from collections import Counter
from fractions import Fraction
from itertools import combinations
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from near import run
from optimize import accelerated, clip, nearest, schedule
from strict import mixed, stress
from support import Support
from verify import check_grid, read, require, verify


def complete(sizes):
    return [[i,x,y] for i in range(4) for x in range(sizes[i]) for y in range(sizes[(i+1)%4])]


def explicit(rows):
    return [(j, k, q%2) for j,(p,_,v) in enumerate(rows)
            for k,(q,w,_) in enumerate(rows) if (p+1)%4 == q and w == v]


def brute(rows):
    # Two fork tests on a bit mask. Completely separate from production-style scoring.
    tests = []
    for i, j, parity in explicit(rows):
        mask = (1 << i) | (1 << j)
        tests.append((mask, mask*parity))
    return min(sum(cut & pair != fork for pair, fork in tests) for cut in range(1 << len(rows)))


def direct_score(bits, wedges):
    return sum(bits[i] != p or bits[j] != p for i,j,p in wedges)


def passes(rows, g):
    m = len(rows)
    wedges = explicit(rows)
    numer = [(13*i+7*m+1) % (i%4+2) for i in range(m)]
    denom = [i%4+1 for i in range(m)]
    value, bits, a, b = g.threshold(numer, denom)
    expected = [[0]*m, [0]*m]
    y = [Fraction(x,d) for x,d in zip(numer,denom)]
    for i,j,p in wedges:
        winner = (min if p else max)((y[i],i),(y[j],j))[1]
        expected[p][winner] += 1
    require(expected == [a,b] and value == direct_score(bits,wedges), "assignment tie or threshold")
    thresholds = set(y) | {Fraction(1)}
    require(value == min(direct_score([t <= e for e in y],wedges)
                         for t in thresholds if t > 0), "all threshold groups")
    for H,L in ((2,5),(7,14),(11,3)):
        raw = [(i*i+5*i+3*m) % (L+1) for i in range(m)]
        even, odd = g.smooth(raw, L, H)
        tally = [[0]*m, [0]*m]
        smooth = 0
        for i,j,p in wedges:
            u,v = (L-raw[i], L-raw[j]) if p else (raw[i], raw[j])
            z = max(-L, min(L,H*(u-v)))
            tally[p][i] += L+z
            tally[p][j] += L-z
            # Huber surrogate in exact units of 4*H*L^2.
            dif = H*abs(u-v)
            term = (2*H*L*(u+v) + (dif*dif if dif <= L else 2*L*dif-L*L))
            require(0 <= 4*H*L*max(u,v)-term <= L*L, "Huber sandwich")
            smooth += term
        require(tally == [even,odd], "prefix sums")
        score, bits, _, _ = g.threshold(raw, L, 4*H)
        require(score == direct_score(bits, wedges) and score*(4*H-2)*L*L <= smooth,
                "clipped threshold")
        ys = [Fraction(v,L) for v in raw]
        lo, hi = Fraction(1,4*H), 1-Fraction(1,4*H)
        ts = [z for z in set(ys) | {hi} if lo < z <= hi]
        require(score == min(direct_score([t <= e for e in ys], wedges) for t in ts),
                "clipped sweep")


def all_small():
    counts = Counter()
    for dims in ((1,2,1,2), (1,2,2,1)):
        edges = complete(dims)
        for m in range(len(edges)+1):
            for selection in combinations(edges,m):
                rows = list(selection)
                support = Support(rows)
                optimum = brute(rows)
                counts["supports"] += 1
                counts["orientations"] += 1 << m
                counts["positive"] += int(optimum > 0)
                passes(rows, support)
                for method,h in (("trim",1),("zero",2),("shifted",3),("accelerated",4)):
                    out = run(rows,h,method,full=True)
                    counts["forced_runs"] += 1
                    counts["forced_iterations"] += out["rounds"]
                    require(sum(out["charge"]) <= out["scale"]*optimum and
                            optimum <= out["score"] <= (h+1)*optimum//h,
                            "proof sandwich")
    return counts


def scalar():
    tested = 0
    for D in range(1,8):
        for c in range(D+1):
            for h in range(1,4):
                B = 2*h
                r, N = D-c, B*(D+c)
                start = max(0,B*c-r)
                for b,q in ((0,c),(1,D)):
                    def F(x):
                        return (x-b*N)**2+2*r*x
                    require(F(start)-min(F(i) for i in range(N+1)) <= B**2*q*q, "shift")
                    for n in range(N+1):
                        for g in range(-c, D+1):
                            next_n = clip(n-g,N)
                            require(2*g*(n-b*N) <= F(n)-F(next_n)+2*c*D, "motion")
                            tested += 1
    for h in range(1,80):
        T=schedule("accelerated",h)
        require(T*(T-1) < 8*h*(h+1) <= T*(T+1) and T <= 3*h+1, "step count")
        for m in range(2,32):
            Q = 4*m*(T+2)
            for b in range(1,m):
                start = nearest(Q*b,m)
                for bit,q in ((1,m-b),(0,b)):
                    require(4*m*((start-Q*bit)**2+T*Q) <= (4*q-1)*Q*Q, "grid credit")
    return tested


def example():
    return sorted([[i,x,x] for i in range(4) for x in range(3)]
                  + [[0,0,1],[1,0,2],[1,1,0],[2,2,1]])


def expect_failure(call):
    try:
        call()
    except ValueError:
        return
    raise ValueError("invalid record accepted")


def connected():
    tests = []
    for k,n,w in ((8,2,12),(8,12,192),(12,6,192)):
        rows = stress(k,n,w)
        g = Support(rows)
        require(all(a*b and a != b for a,b in g.degrees), "strict and two-sided")
        cheap = g.score([int(a<b) for a,b in g.degrees])
        fixed = [g.score([i]*len(rows)) for i in (0,1)]
        trial = g.score(mixed(rows))
        require(cheap >= (k-1)*n**3 and min(fixed) >= 2*w*w, "baseline bounds")
        require(trial <= k//2*(n+k)**3+2*k*(n+k)+4*w+4*(n+k), "feasible bound")
        out = run(rows,16)
        require(sum(out["charge"]) <= trial*out["scale"], "valid against alternative")
        require(out["score"] < min(cheap, *fixed), "strict improvement")
        tests.append(dict(k=k, n=n, width=w, edges=len(rows), cheap=cheap, fixed=fixed,
                          mixed=trial, score=out["score"], numerator=sum(out["charge"]),
                          scale=out["scale"], rounds=out["rounds"]))
    return tests


def diagnostics():
    rows = example()
    require(read(HERE/"example.json") == rows, "example file")
    optimum = brute(rows)
    base = Support(rows)
    control = run(rows,16)
    require(control["score"] == optimum == 10, "strict example")
    for change in ({"support":"0"*64},{"charge":[0]*len(rows)},{"score":0},{"scale":0},
                   {"even_head":[False]*len(rows)},{"rounds":-1},{"h":True}):
        expect_failure(lambda: verify(rows,dict(control, **change),16))
    expect_failure(lambda: verify(rows[:-1],control,16))
    expect_failure(lambda: verify(rows,control,8))
    expect_failure(lambda: check_grid([3,0,0],[3,0,0],1))
    expect_failure(lambda: run(rows+[rows[-1]],1))
    expect_failure(lambda: run([[3,0,2**64]],1))
    for w in (7, 8, 9, 64):
        # Test ratios below, at and above the trim freeze threshold.
        control_rows = complete((w,1,w,1))
        y = run(control_rows,2,"trim",full=True)
        require(y["score"] == 2*w, "trim threshold")
    diagnostics = []
    for method in ("trim","zero","shifted","accelerated"):
        for h in ((1,2) if method=="trim" else (1,4,16)):
            out = run(rows,h,method)
            diagnostics.append({key:out[key] for key in ("method","h","score","rounds","cap")})
    for h in (1,4,16,51):
        for sizes in ((64,1,64,1),(7,7,7,7),(1,24,2,3),(0,7,2,13)):
            data = complete(sizes)
            g = Support(data)
            T = schedule("accelerated",h)
            for candidate in accelerated(g,h):
                pass
            value, _, (charges,scale) = candidate
            require((2*h+1)*12*(T*(T+1)//2)*value <= 2*(h+1)*sum(charges),
                    "standalone terminal certificate")
            full = run(data,h,full=True)
            require(full["rounds"] == T, "terminal rounds")
    return dict(exact=optimum, initial=min(base.score(x) for x in
                ([0]*16, [1]*16,[int(a<b) for a,b in base.degrees])),
                runs=diagnostics)


if __name__ == "__main__":
    result = dict(small=all_small(), motion=scalar(), example=diagnostics(), connected=connected())
    rendered=(json.dumps(result, indent=2, sort_keys=True)+"\n").encode()
    if sys.argv[1:] == ["--generate"]:
        sys.stdout.buffer.write(rendered)
    else:
        require(not sys.argv[1:] and rendered == (HERE/"expected.json").read_bytes(), "replay")
        print("verified")
