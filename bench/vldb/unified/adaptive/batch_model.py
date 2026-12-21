"""Independent block union and cross-query witness ownership."""
from bisect import bisect_left
from collections import defaultdict

import join_model
from scale_panel import levels


def contains(sorted_ids,lo,hi):
    i = bisect_left(sorted_ids,lo)
    return i<len(sorted_ids) and sorted_ids[i]<=hi


def expected(source,queries,leaves):
    refs = list(join_model.oracle(source,queries,leaves))
    keys = {(s,x) for s,p,_,r in queries for x in (p,r)}
    labels = defaultdict(set)
    for s,p,o in join_model.triples(source):
        if (s,p) in keys:
            labels[s,p].add(o)
    common = dict(decoded=sum(len(labels[k]) for k in keys), unique_stars=len(keys))
    scans = []
    known = own = other = 0
    for s,p,q,r in queries:
        xs = sorted(labels[s,p])
        ys = sorted(labels[s,r])
        left = []
        for x in xs:
            if (x,q) not in keys or not ys:
                left.append(x)
            else:
                n = len(labels[x,q]&labels[s,r])
                known += 1
                if x==s:
                    own += n
                else:
                    other += n
        scans.append((q,xs,ys,left))
    tree = list(levels(leaves))
    retained = [0,0]
    saved = [0,0]
    reused = [0,0]
    calls = 1
    size = 28
    opened = gathered = 0
    predicates = {q for _,_,q,_ in queries}
    for height,level in enumerate(tree):
        root = height==len(tree)-1
        for d in level:
            a,b,c = d.low
            e,f,g = d.high
            anchor = root or any(a<=s<=e and b<=p<=f for s,p in keys)
            middle = residual = False
            for q,xs,ys,left in scans:
                if (root or b<=q<=f) and (bool(ys) if root else contains(ys,c,g)):
                    middle |= bool(xs) if root else contains(xs,a,e)
                    residual |= bool(left) if root else contains(left,a,e)
            if anchor or middle:
                size += d.length
                calls += 1
                opened += int(height==0)
            if height==0 and anchor:
                gathered += 1
                candidates = [q for q in predicates if root or b<=q<=f]
                keep = bool(candidates) and (root or a!=e or any((a,q) not in keys for q in candidates))
                for i,(retain,use) in enumerate([(bool(candidates),middle),(keep,residual)]):
                    retained[i] += d.length*int(retain)
                    saved[i] += int(retain)
                    reused[i] += int(retain and use)
    single = dict(bytes=sum(e["forest"] for e in refs)-28*(len(refs)-1),
                  seeks=sum(e["forest_calls"] for e in refs)-(len(refs)-1),
                  leaves=sum(e["forest_leaves"] for e in refs),
                  decoded=sum(e["decoded"] for e in refs),
                  saved_bytes=sum(e["peel_retained"] for e in refs),
                  self_hits=sum(e["self_hits"] for e in refs),
                  unique_stars=sum(1+int(p!=r) for _,p,_,r in queries))
    common.update(bytes=size,seeks=calls,leaves=opened,anchor_leaves=gathered)
    plain = dict(common,saved_bytes=retained[0],saved_leaves=saved[0],reused=reused[0],
                 known_rows=0,self_hits=0,cross_hits=0)
    shared = dict(common,saved_bytes=retained[1],saved_leaves=saved[1],reused=reused[1],
                  known_rows=known,self_hits=own,cross_hits=other)
    return dict(answers=[{k:ref[k] for k in ("sample","rows","hash","witnesses")} for ref in refs],
                many_single=single,many_pages=plain,many_stars=shared)
