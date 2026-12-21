"""Layer matching from BFS depths, exact archive coverage from raw strips."""
from bisect import bisect_left,bisect_right
from collections import Counter

import page_check
from panel import require
import planes_model
import reach_oracle
from scale_panel import levels


def strips(source,p,n,cap,mode):
    with source.open("rb") as data:
        for block in page_check.adaptive(data,n,cap,mode,Counter()):
            pairs = [(s,o) for s,q,o in block if p==q]
            if not pairs:
                yield None
                continue
            xs = sorted({s for s,_ in pairs})
            ys = {o for _,o in pairs}
            rank = {x:i for i,x in enumerate(xs)}
            b = planes_model.band_width([(rank[s],o) for s,o in pairs],len(xs),len(ys))
            words = (len(pairs)+63)//64
            yield set(xs),ys,len(pairs),words,b


def cover(tree,physical,p,frontier,metrics):
    cost = Counter(bytes=0,blocks=0,leaves=0)
    keys = list(map(sorted,frontier))
    for height,nodes in enumerate(tree):
        root = len(nodes)==1
        for i,d in enumerate(nodes):
            if not root and not d.low[1]<=p<=d.high[1]:
                continue
            hits = [len(ids) if root else bisect_right(ids,d.high[a])-bisect_left(ids,d.low[a])
                    for a,ids in zip((0,2),keys,strict=True)]
            if not any(hits):
                continue
            cost.update(bytes=d.length,blocks=1,leaves=int(height==0))
            metrics.update(separate=sum(map(bool,hits))*d.length,
                           per_label=sum(hits)*d.length)
            if not height and physical[i]:
                xs,ys,n,words,b = physical[i]
                if not xs.isdisjoint(frontier[0]) or not ys.isdisjoint(frontier[1]):
                    metrics.update(entries=n,terminals=words,budget=b*words)
    return cost


def schedule(pair_ids,distance,layers,graph,tree,physical,p,oracle,serial):
    limits = oracle["stops"]
    depth = [[0]*len(side) for side in layers]
    known = [{parts[0][0] for parts in side} for side in layers]
    exhausted = [0,0]
    metrics = Counter(entries=0,terminals=0,budget=0,decoded=0,
                      separate=28,per_label=28,bytes=28,seeks=1,leaves=0,layers=0)
    rounds = []
    while True:
        chosen = []
        active = [set(),set()]
        for i,j,_ in pair_ids:
            if i in active[0] or j in active[1]:
                continue
            if not reach_oracle.decided(depth,limits,distance,i,j):
                active[0].add(i)
                active[1].add(j)
                chosen.append([i,j])
                if serial:
                    break
        if not chosen:
            break
        frontier = [set(),set()]
        positions = [0,0]
        fresh = [0,0]
        for side in range(2):
            for k in active[side]:
                step = depth[side][k]
                labels = layers[side][k][step]
                frontier[side].update(labels)
                positions[side]+=len(labels)
                depth[side][k]+=1
                if step+1==limits[side][k]:
                    exhausted[side] |= 1<<k
                else:
                    following = layers[side][k][step+1]
                    fresh[side]+=len(following)
                    known[side].update(following)
            metrics.update(decoded=sum(len(graph[side].get(x,())) for x in frontier[side]))
        io = cover(tree,physical,p,frontier,metrics)
        rounds.append(dict(selected=chosen,frontier=list(map(len,frontier)),positions=positions,
                           inserted=fresh,reached=list(map(len,known)),exhausted=exhausted.copy(),**io))
        metrics.update(bytes=io["bytes"],leaves=io["leaves"],seeks=io["blocks"],layers=2*len(chosen))
        require(metrics["layers"]<=2*oracle["optimum"],"exceeds double optimum")
    require(metrics["layers"]>=oracle["optimum"],"infeasible layer schedule")
    return dict(rounds=rounds,metrics=metrics)


def forecast(source,leaves,cap,mode,trial,serial):
    packet,_,pairs,distance,layers,graph = trial
    p,n = packet["predicate"],packet["rows"]
    tree = list(levels(leaves))
    physical = list(strips(source,p,n,cap,mode))
    require(len(physical)==len(leaves),"physical leaf count")
    oracle = reach_oracle.optimum([[len(layer) for layer in side] for side in layers],distance,pairs)
    answer = [k for k,(i,j,_) in enumerate(pairs) if distance[i][j]]
    result = dict(oracle=oracle,accepted=answer,
                  matching=schedule(pairs,distance,layers,graph,tree,physical,p,oracle,False))
    if serial:
        result["serial"] = schedule(pairs,distance,layers,graph,tree,physical,p,oracle,True)
    return result
