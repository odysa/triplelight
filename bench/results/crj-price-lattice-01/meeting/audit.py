"""Audit the public projections, without constructing posting streams."""
import csv
import json
import sys
from fractions import Fraction as Q
from hashlib import sha256
from itertools import permutations
from math import lcm
from pathlib import Path

if not __debug__:
    raise RuntimeError("Assertions required")
game, raw, sample = map(Path, sys.argv[1:])


def read(folder, name, digest):
    data = (folder/name).read_bytes()
    assert sha256(data).hexdigest() == digest
    return data.decode()


def select(rows, key):
    row, = (r for r in rows if (r[key], r['model']) == ('c2rpqs/143', 'meeting'))
    return row


G = select(map(json.loads, read(game, 'evidence.jsonl', '10ed16543bcfc4da6a8797ca79770968aae9a30e62645fbaa2122751d1184eab').splitlines()), 'id')
R = select(map(json.loads, read(raw, 'faces.jsonl', '3035225988bac7bbfb46fe0826a993853ebcc71df07851b95ab68f885f1a6beb').splitlines()), 'id')
S = select(json.loads(read(sample, 'laws.json', '6282054059b0ccf8b6113ee684d05b555d08984fdf3598fa8501c499aaf86ef1')), 'batch')
T = select(csv.DictReader(read(sample, 'costs.tsv', '4fe508df302ab7e75a8b92cb50c09fa8b400eb85e0470b4b0183bf15e1afe5c8').splitlines(), delimiter='\t'), 'batch')
assert R['prices'] == G['concave']['dual'] and G['roots'] == S['roots'] == 16096
axes = (1, 2, G['roots'])
assert [k for k, _ in R['prices']] == list(axes)
assert R['rounds'][-1]['pending'] == 0 and R['rounds'][-1]['lower'] == R['lower']
assert R['initial'] == G['initial']


def cap(item, k):
    return sum(min(k, i)*n for i, n in item['curve'])


def project(item):
    return tuple(cap(item, k) for k in axes)


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


floor = {}
for cut in G['cuts']:
    assert cut['steps'][-1]['pending'] == 0
    assert cut['steps'][-1]['lower'] == sum(w*cap(cut, k) for k, w in cut['weights'])
    if len(cut['weights']) == 1:
        (k, w), = cut['weights']
        assert w > 0
        floor[k] = cap(cut, k)
w = tuple(x for _, x in R['prices'])
mu = Q(R['lower'], sum(wi*floor[k] for k, wi in R['prices']))
assert mu == Q(G['concave']['value']) == Q(S['value']) == Q(T['ideal'])
ch = R['chain']
a, top = map(project, ch['anchors'])
assert ch['projected'] == sum(n for _, n in ch['changes']) == 2692
x, y = [tuple(z) for z, n in ch['changes'] if any(z) for _ in range(n)]
assert dot(w, x) == dot(w, y) == 0 and dot(w, a) == R['lower']
corner = {(i, j): tuple(o+i*u+j*v for o, u, v in zip(a, x, y, strict=True))
          for i in range(2) for j in range(2)}
assert top == corner[1, 1]
for key, costs in corner.items():
    gaps = {}
    for i, cut in enumerate(G['cuts']):
        if all(k in axes for k, _ in cut['weights']):
            observed = sum(wt*costs[axes.index(k)] for k, wt in cut['weights'])
            if observed < cut['steps'][-1]['lower']:
                gaps[i] = cut['steps'][-1]['lower']-observed
    if key == (0, 1):
        assert gaps == {16:1422310, 18:491591, 19:255585, 22:5327}
        print('forbidden', costs, 'cut deficits', gaps)
    else:
        assert not gaps
# The observed support is 00, 11, 10. Recover its probabilities algebraically.
d = x[0]*y[1]-x[1]*y[0]
u, v, z = (mu*floor[k]-o for k, o in zip(axes, a))
px = (u*y[1]-v*y[0])/d
py = (v*x[0]-u*x[1])/d
assert px*x[2]+py*y[2] == z and d == -191863
p = (1-px, py, px-py)
D = lcm(*(x.denominator for x in p))
assert D == 60679682819 == S['denominator']
support = S['support']
assert p == tuple(Q(a['probability']) for a in support)
assert list(map(project, support)) == [a, top, corner[1, 0]]
assert all(any(c['curve'] == r['curve'] and c['plan'] == r['plan'] for c in G['cuts']) for r in support)
assert ch['anchors'][1]['curve'] == support[1]['curve']
assert ch['anchors'][1]['plan'] not in {r['plan'] for r in support}
print('value', mu, 'weights', tuple(int(q*D) for q in p), 'slots', D)
# Compare piecewise-linear mean and lower chord at all breakpoints of both.
points = sorted(set(floor) | {m for r in support for m, _ in r['curve']})
for k in points:
    left, right = max(i for i in floor if i<=k), min(i for i in floor if i>=k)
    lb = floor[left] if left == right else Q((right-k)*floor[left]+(k-left)*floor[right],right-left)
    assert dot(p, [cap(r, k) for r in support]) <= mu*lb
print('paid caps', axes, 'all-cap breakpoints', len(points), 'last cap', points[-1])
# By modular doubling, F_t is the sum of the three residual masses in slot units / D.
res = [int(q*D) for q in p]
levels = []
for _ in range(120):
    assert min(res) and sum(res) in (D, 2*D)
    levels.append(sum(res)//D)
    res = [2*x%D for x in res]
assert pow(2, 1019826600, D) == 1
assert levels[:12] == [1]+[2]*6+[1]*5
partial = sum(Q(n, 2**i) for i, n in enumerate(levels))
lo, hi = partial+Q(2,2**120), partial+Q(4,2**120)
assert Q(T['tree_bits_low']) < lo < hi < Q(T['tree_bits_high'])
assert int(lo*10**25) == int(hi*10**25) == 29848624453877619642476008
print('mean times 10^25, floor', int(lo*10**25))


def contiguous(masses):
    # All candidate dyadic boundaries align by depth 7. Separation at t=20
    # makes the number of remaining non-dyadic boundaries constant thereafter.
    edges = [sum(masses[:i]) for i in range(1,len(masses))]
    assert min(masses) > Q(1,2**20)
    assert all((x*2**20).denominator % 2 == 1 for x in edges)
    unresolved = []
    for t in range(21):
        bins = {int(v) for x in edges if (v := x*2**t).denominator > 1}
        unresolved.append(len(bins))
    return sum(Q(n, 2**i) for i,n in enumerate(unresolved))+Q(unresolved[-1], 2**20)


assert {contiguous(q) for q in permutations(p)} == {Q(3)} == {Q(T['interval_bits'])}
for h,t in [(6,7),(7,11)]:
    gap = min(q%Q(1, 2**h) for q in p)
    assert gap > Q(1,2**t)
    print('h', h, 'minimum unaligned mass', gap)
four = {}
for i,j,k in permutations(range(3)):
    q = Q(int(p[i]*128),128)
    parts = (q, p[j], p[i]-q, p[k])
    cost = contiguous(parts)
    assert four.setdefault(i,cost) == cost
    if (i,j,k) == (1,0,2):
        assert q == Q(11,128) and lcm(*(x.denominator for x in parts)) == 128*D
assert min(four.values()) == four[1] == Q(3057,1024)
print('four pieces', four, 'threshold',128*D)
