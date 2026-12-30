"""Direct transcript check with torsion, complete named purchases and split classes."""
from collections import Counter
from itertools import combinations
from runpy import run_path
import sys


def criterion(r, c, hist, mask, w):
    nr, nc, hh = Counter(r), Counter(c), Counter(hist)
    rows = [i for i in range(3) if not mask >> i & 1]
    cols = [j for j in range(3) if not mask >> (3+j) & 1]
    links = {}
    for g,h in set((r[i], c[j]) for i in rows for j in cols):
        s = min(hh[g,h], nr[g]*nc[h]-hh[g,h])
        if s:
            links[g,h] = s
    rg, ch = Counter(g for g,h in links), Counter(h for g,h in links)
    active = {(g,h) for (g,h),s in links.items() if max(s, rg[g], ch[h]) > 1}
    for i,u in combinations(rows, 2):
        for j,v in combinations(cols, 2):
            if r[i] != r[u] and c[j] != c[v]:
                continue
            if (r[i],c[j]) not in active or (r[u],c[v]) not in active:
                continue
            if any((w[i,j][k]+w[u,v][k]-w[i,v][k]-w[u,j][k])%n
                   for k,n in enumerate((6,3))):
                return False
    return True


def main(fine):
    families = run_path("short.py")["families"](3, 3, fine)
    tally = Counter()
    for (r,c,h),worlds in families.items():
        if len(worlds) < 2:
            continue
        # Includes zero divisors and a coupled second component.
        w = {(i,j):((1+2*i)*(1+3*j), (i-j)**2+i*j*j)
             for i in range(3) for j in range(3)}
        scores = [tuple(sum(w[x][k] for x in a)%n for k,n in enumerate((6,3)))
                  for a in worlds]
        for mask in range(64):
            reads = {}
            for a, score in zip(worlds, scores):
                seen = frozenset((i,j) for i,j in a if mask & (1 << i | 8 << j))
                reads.setdefault(seen, set()).add(score)
            direct = all(len(options) == 1 for options in reads.values())
            if direct != criterion(r, c, h, mask, w):
                raise AssertionError((r,c,h,mask,reads))
            tally[direct] += 1
    print('refinement', fine, 'nontrivial family-mask pairs', dict(tally))


if __name__ == '__main__':
    main(int(sys.argv[1]))
