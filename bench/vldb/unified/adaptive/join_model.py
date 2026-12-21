"""Independent endpoint counts and byte covers for the on-disk join."""
from bisect import bisect_left, bisect_right
from collections import Counter,defaultdict

from page_check import TRIPLE
from scale_panel import levels

MASK = (1 << 64)-1


def digest(items):
    h = 0
    def word(x):
        nonlocal h
        v = h ^ x
        h = ((v<<23 | v>>41)*0x9e3779b97f4a7c15) & MASK
    for y,c in items:
        word(y)
        word(c)
    word(0)
    word(len(items))
    return h


def triples(path):
    with path.open("rb") as raw:
        while data := raw.read(16384*TRIPLE.size):
            yield from TRIPLE.iter_unpack(data)


def covers(tree,subject,p,q,r,xs,ys):
    """Per-node costs for complete probes, union by X and union by both axes."""
    pages = dict(repeated=28,union=28,forest=28,repeat_calls=1,forest_calls=1,
                 repeat_leaves=0,forest_leaves=0,reused=0,saved=0,retained=0,anchors=0)
    for height,level in enumerate(tree):
        root = height==len(tree)-1
        for d in level:
            a,b,c = d.low
            e,f,g = d.high
            first = root or (a<=subject<=e and b<=p<=f)
            second = (p!=r) and (root or (a<=subject<=e and b<=r<=f))
            anchor = first or second
            predicate = root or b<=q<=f
            hits = 0
            if predicate and ys:
                hits = len(xs) if root else bisect_right(xs,e)-bisect_left(xs,a)
            middle = hits>0 and (root or bisect_left(ys,c)<bisect_right(ys,g))
            times = int(first)+int(second)+hits
            once = int(anchor or middle)
            pages["repeated"] += times*d.length
            pages["union"] += int(times>0)*d.length
            pages["forest"] += once*d.length
            pages["repeat_calls"] += times
            pages["forest_calls"] += once
            if height==0:
                pages["repeat_leaves"] += times
                pages["forest_leaves"] += once
                pages["anchors"] += int(anchor)
                pages["reused"] += int(anchor and middle)
                pages["saved"] += int(anchor and predicate)
                pages["retained"] += int(anchor and predicate)*d.length
    return pages


def oracle(path,queries,leaves):
    required = {(s,a) for s,p,_,r in queries for a in (p,r)}
    stars = defaultdict(set)
    for s,p,o in triples(path):
        if (s,p) in required:
            stars[s,p].add(o)
    needed = defaultdict(list)
    for i,(s,p,q,r) in enumerate(queries):
        if stars[s,r]:
            for x in stars[s,p]:
                needed[x,q].append(i)
    matches = [Counter() for _ in queries]
    seen = Counter()
    for x,q,y in triples(path):
        for i in needed.get((x,q),()):
            seen[i] += 1
            s,_,_,r = queries[i]
            if y in stars[s,r]:
                matches[i][y] += 1
    tree = list(levels(leaves))
    for i,(s,p,q,r) in enumerate(queries):
        xs,ys = sorted(stars[s,p]),sorted(stars[s,r])
        expected = sorted(matches[i].items())
        costs = covers(tree,s,p,q,r,xs,ys)
        yield dict(sample=i,rows=len(expected),witnesses=sum(matches[i].values()),hash=digest(expected),
                   decoded=len(xs)+(len(ys) if p!=r else 0),middle=seen[i],**costs)
