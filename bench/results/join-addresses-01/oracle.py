"""Differential test by complete enumeration of sorted binary assignments.

The reference never constructs a tight band, a rank tree, or a representative.
For each tiny workload it materializes all answer positions and occurrences.
"""
import argparse
from collections import defaultdict, Counter
import hashlib
from itertools import product, accumulate
import json
from pathlib import Path
import subprocess


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def classes(r, m):
    rows = [tuple(i for i in range(m) if mask >> i & 1) for mask in range(1, 1 << m)]
    groups = defaultdict(list)
    for choice in product(rows, repeat=r):
        # Retain every row order. Interior prefix positions depend on it.
        word = sum(choice, ())
        counts = tuple(word.count(g) for g in range(m))
        if min(counts):
            groups[tuple(map(len, choice)), counts].append(word)
    return groups


def value(mask, g, m):
    # Every binary signature in coordinate 0. An independently varying
    # small nonnegative signature in coordinate 1 exercises ties and zeros.
    v = mask >> g & 1
    h = (mask >> ((g+1) % m)) & 1
    return v, (2*h + g + mask) % 4


def process(d, counts, words, pairs, stats, examples):
    req = [len(d), len(counts), *d]
    for c, (a,b) in zip(counts, pairs):
        req.extend([c, a, b])
    n = sum(d)
    keys = [row[0] if min(row) == max(row) else "-" for row in zip(*words)]
    slot_info = [[g] for g in keys]
    responses = []
    sizes = []
    for p, weights in enumerate(zip(*pairs)):
        weights_at = [tuple(weights[g] for g in word) for word in words]
        starts = [tuple(accumulate(v,initial=0)) for v in weights_at]
        products = [tuple((x,j,g) for x,g in enumerate(word) for j in range(weights[g]))
                    for word in words]
        total = len(products[0])
        require(all(len(v)==total for v in products), "length changed")
        sizes.append(total)
        fixed_cuts = [(a[0] if min(a)==max(a) else "-") for a in zip(*starts)]
        minimum = [min(a) for a in zip(*weights_at)]
        for x in range(n):
            y = fixed_cuts[x]
            slot_info[x].extend([y, minimum[x] if y!="-" else 0])
            stats["cut_tests"]+=1
            stats["certain_cuts"]+=int(y!="-")
            stats["singleton_keys"]+=int(p==0 and keys[x]!="-")
        for rank in range(total+1):
            req.extend([p,rank])
            stats["rank_tests"]+=1
            if rank==total:
                responses.append("end")
                stats["end"]+=1
                continue
            matches = [group[rank] for group in products]
            x,j,g = matches[0]
            fixed = all((a,b)==(x,j) for a,b,_ in matches)
            require(fixed == (fixed_cuts[x]!="-" and j<minimum[x]), "entry test")
            event = None
            if fixed:
                key = g if all(c==g for _,_,c in matches) else "-"
                responses.append(f"{x},{j},{key}")
                stats["fixed"]+=1
                if fixed_cuts[x+1]=="-":
                    stats["partial_entries"]+=1
                    event = "partial_entry"
                if key=="-":
                    stats["address_without_key"]+=1
                if key=="-" and fixed_cuts[x+1]!="-":
                    event="equal_weight_key_ambiguity"
            else:
                responses.append("?")
                if all(a==x for a,_,_ in matches):
                    stats["owner_only"]+=1
                    event="owner_without_ordinal"
            if event and event not in examples:
                examples[event]=dict(degrees=d, counts=counts, words=words[:8], weights=weights,
                                     rank=rank, actual=matches[:8], address=responses[-1])
    first = {word[0] for word in words}
    want = sizes + [len(first), min(first)] + sum(slot_info, []) + responses
    return " ".join(map(str, req)), " ".join(map(str,want))


def run(binary, smoke):
    dims = [(1,1),(2,2),(2,3)] if smoke else [
        *product(range(1,5),repeat=2), (2,5), (5,2), (3,5), (5,3),
    ]
    stats=Counter()
    examples={}
    h=hashlib.sha256()
    pending=[]
    def submit():
        if not pending:
            return
        req = "".join(s+"\n" for s,_ in pending)
        child = subprocess.run([binary,"tiny"],input=req,text=True,stdout=subprocess.PIPE,check=True)
        for (q,ans), result in zip(pending,child.stdout.splitlines(),strict=True):
            require(ans==result,dict(request=q,expected=ans,actual=result))
        h.update(child.stdout.encode("ascii"))
        pending.clear()

    for r,m in dims:
        grouped=classes(r,m)
        stats["matrices"]+=sum(map(len,grouped.values()))
        stats["margins"]+=len(grouped)
        for mask in range(1<<m):
            pairs=[value(mask,g,m) for g in range(m)]
            for (d,c),words in grouped.items():
                pending.append(process(d,c,words,pairs,stats,examples))
                stats["profiles"]+=1
                if len(pending)>=1024:
                    submit()
    submit()
    if not smoke:
        require(len(examples)==3, "missing edge cases")
    return dict(dimensions=dims,counts=stats,examples=examples,sha256=h.hexdigest())


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("binary",type=Path)
    ap.add_argument("--smoke",action="store_true")
    args=ap.parse_args()
    print(json.dumps(run(args.binary.resolve(strict=True),args.smoke),indent=2,sort_keys=True))
