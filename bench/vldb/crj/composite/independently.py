"""Slow controls. Traverse from scratch at each reverse cut, using ordinal cell keys."""
from collections import defaultdict
from itertools import permutations,product
from .projection import Price,check,compile_plan,cuts
from .replay import expected
from .workloads import Graph,Request,RATES,requests


def brute(job):
    graph=job.graph
    p,q=RATES[job.rate]
    out,inc=defaultdict(set),defaultdict(set)
    for x,y in graph.arcs:
        out[x].add(y)
        inc[y].add(x)
    queue=[graph.goal]
    backward=[]
    for node in queue:
        for parent in sorted(inc[node]):
            backward.append(parent)
            if parent not in queue:
                queue.append(parent)
        backward.append(None)
    for rank in range(len(backward)+1):
        reached=set(backward[:rank])-{None}
        paid=set()
        count=0
        closed=set()
        if rank!=len(backward) and graph.known:
            for root in dict.fromkeys(graph.roots):
                if root in reached or (root==graph.goal and graph.star):
                    continue
                order=[root]
                found=False
                for node in order:
                    if node in closed:
                        continue
                    for pos,child in enumerate([*sorted(out[node]),None]):
                        paid.add((node,pos))
                        count+=1
                        if child is None:
                            continue
                        if child==graph.goal or (job.meeting and child in reached):
                            found=True
                            break
                        if child not in order:
                            order.append(child)
                    if found:
                        break
                if not found and root!=graph.goal:
                    closed.update(order)
        yield Price(rank+len(paid),rank+count,
                    (p+q)*rank+q*len(paid)+p*count)


def small():
    labels=(10,20,30)
    arcs=list(product(labels,repeat=2))
    for mask in range(512):
        edges=tuple(e for i,e in enumerate(arcs) if (mask>>i)&1)
        for index,order in enumerate(permutations(labels)):
            graph=Graph("tiny",edges,order,30)
            for rate,meet in product(RATES,(False,True)):
                yield Request(graph,rate,meet,bool(index&1),bool(mask&1))


def crosscheck(name, iterable):
    total=early=waived=positions=mixed=0
    for job in iterable:
        reference=list(brute(job))
        calculated=list(cuts(compile_plan(job)))
        check(calculated==reference,"cut mismatch")
        receipt=expected(job)
        best=Price(*(min(column) for column in zip(*reference)))
        check(receipt.optima==best,"wrong denominator")
        p,q=RATES[job.rate]
        check(receipt.cost.weighted<=2*best.weighted,"bound")
        mixed+=int(q*best.distinct+p*best.deliveries<best.weighted)
        total+=1
        early+=receipt.meter["composite_early"]
        waived+=receipt.meter["composite_waived"]
        positions+=len(reference)
    print(name,"schedules",total,"cuts",positions,"strict",early,"waived",waived,
          "incompatible optima",mixed)


if __name__=="__main__":
    crosscheck("fixed",requests())
    crosscheck("three",small())
