"""Finite ordinary words, closure erasure and exact weighted reverse-prefix prices."""
from collections import defaultdict
from dataclasses import dataclass
from typing import NamedTuple
from .workloads import MAX, RATES, Request


class Invalid(ValueError):
    """Fixed strings only, so malformed raw inputs never become public output."""


def check(test, reason):
    if not test:
        raise Invalid(reason)


class Cell(NamedTuple):
    head: int
    previous: int
    child: int | None
    owner: int = 0

    @property
    def key(self):
        return self.head,self.previous


def word(adjacency, start, certificates, goal=None):
    """One FIFO word. A skip replaces a posting without enqueuing its children."""
    pending = [start]
    queued = {start}
    for head in pending:
        if head in certificates:
            yield Cell(head,0,None,certificates[head])
            continue
        previous = 0
        for child in sorted(adjacency.get(head,())):
            yield Cell(head,previous,child)
            if child == goal:
                return
            if child not in queued:
                pending.append(child)
                queued.add(child)
            previous = child
        yield Cell(head,previous,None)


@dataclass(frozen=True)
class Plan:
    request: Request
    order: tuple
    truth: dict
    zeros: dict
    predicates: int
    left: dict
    right: tuple


def compile_plan(job):
    """Compile from triples only. Positive truth is independent of the ordered words."""
    g = job.graph
    check(job.rate in RATES and all(type(b) is bool for b in (
        job.reverse,job.inverse,job.meeting,g.known,g.star)), "configuration")
    check(g.roots and all(type(v) is int and 1<=v<=MAX for v in (*g.roots,g.goal)),
          "invalid endpoint")
    selected,opposite = defaultdict(set),defaultdict(set)
    subjects,objects = set(),set()
    for x,p,y in job.triples:
        check(all(type(v) is int and 1<=v<=MAX for v in (x,p,y)), "invalid triple")
        subjects.add(x)
        objects.add(y)
        if p!=8:
            continue
        check(g.known,"predicate presence")
        if job.inverse != job.reverse:
            x,y=y,x
        selected[x].add(y)
        opposite[y].add(x)
    order=tuple(dict.fromkeys(g.roots))
    positive=set()
    while True:
        prev=len(positive)
        for x,ys in selected.items():
            if g.goal in ys or not ys.isdisjoint(positive):
                positive.add(x)
        if len(positive)==prev:
            break

    zeros={}
    counts=0
    for x in order:
        if g.star and x==g.goal:
            zeros[x]=x in subjects or x in objects
            counts+=1+int(x not in subjects)
        elif not g.known:
            zeros[x]=False
    truth={x:zeros.get(x,x in positive) for x in order}
    right=tuple(word(opposite,g.goal,{}))
    check(positive=={c.child for c in right if c.child is not None}, "transpose")
    # At every proper reverse cut, prior eligible negatives must have
    # exhausted selected work. Their owners are independent of the cut.
    left={}
    owner={}
    for x in order:
        if x in zeros:
            continue
        cells=tuple(word(selected,x,owner,g.goal))
        check(bool(cells) and (cells[-1].child==g.goal)==truth[x], "projected answer")
        left[x]=cells
        if not truth[x] and x!=g.goal:
            for c in cells:
                owner.setdefault(c.head,x)
    return Plan(job,order,truth,zeros,counts,left,right)


class Price(NamedTuple):
    distinct: int
    deliveries: int
    weighted: int


def cuts(plan):
    """Multiplicity thresholds for all cuts, including final opposite exhaustion."""
    p,q=RATES[plan.request.rate]
    length=len(plan.right)
    ranks={}
    for i,c in enumerate(plan.right,1):
        if c.child is not None:
            ranks.setdefault(c.child,i)
    ends=[0]*(length+1)
    last={}
    for x,steps in plan.left.items():
        barrier=ranks.get(x,length)
        for c in steps:
            if c.owner:
                continue
            ends[barrier]+=1
            last[c.key]=max(last.get(c.key,0),barrier)
            if plan.request.meeting:
                # A meeting requires delivery of this cell, not the next.
                barrier=min(barrier,ranks.get(c.child,length))
    unique=[0]*(length+1)
    for rank in last.values():
        unique[rank]+=1
    f,u=sum(ends),len(last)
    for j in range(length+1):
        f-=ends[j]
        u-=unique[j]
        yield Price(u+j,f+j,q*(u+j)+p*(f+j))
