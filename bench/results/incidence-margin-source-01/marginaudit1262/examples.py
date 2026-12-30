"""Standalone low-corner witnesses, separate from the exhaustive grid runner."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from implementation import Band, PIN, plan
from observations import Projections, fillings, require


def small_low():
    # An 8x8 matrix has three universal vertices on each side. They force
    # the exterior, so probing them never resolves an additional cell.
    r = (4,1,1,1,1)
    matrices = fillings(r,r)
    truth = Projections(r,r,matrices)
    a,b = tuple(range(5)),tuple(range(5,10))
    safe = truth.safe(truth.answers(a,b))
    prices = (7,4,4,4,4)*2
    answers = {}
    for side,allowed in [('joint',1023),('row',31),('col',992)]:
        cost,witness = min((sum(p for i,p in enumerate(prices) if probe >> i & 1),probe)
                           for probe in range(1024) if not probe&~allowed and safe>>probe&1)
        answers[side] = [cost,witness]
    require(answers==dict(joint=[14,33],row=[16,30],col=[16,960]),"small low")
    return dict(local_masks=1024,completions=len(matrices),plans=answers)


def realize(t):
    # Prefix of universal rows and columns, then two hubs, then dyads, then leaves.
    n,f=6*t,2*t
    edges={(i,j) for i in range(n) for j in range(n) if i<f or j<f}
    first_leaf=4*t+1
    upper={(i,j) for i in (f,f+1) for j in range(f,first_leaf)}
    upper.add((first_leaf,first_leaf))
    for j in range(first_leaf+1,n):
        upper.add((f+int(j>=5*t+1),j))
    edges |= upper | {(j,i) for i,j in upper}
    degrees=(n,)*f + (5*t,)*2 + (2*t+2,)*(2*t-1) + (2*t+1,)*(2*t-1)
    require(edges=={(j,i) for i,j in edges},"symmetric witness")
    require(all(sum(x==i for x,y in edges)==v for i,v in enumerate(degrees)),"witness margins")
    uncovered=[(x,y) for x,y in edges if x>=f+2 and y>=f+2]
    require(uncovered==[(first_leaf,first_leaf)],"one exception")
    return len(edges)


def low_family(t):
    spec = [Band(d,d,d,k) for d,k in
            [(6*t,2*t),(5*t,2),(2*t+2,2*t-1),(2*t+1,2*t-1)]]
    fixed,choice=plan(spec,spec)
    require((fixed.kind,fixed.start,fixed.stop)==('forced',0,2*t),"forced exterior")
    require(choice.kind=='low' and choice.cost==20*t and
            choice.row_only==choice.col_only==4*t*t+10*t-1,"large low",t,choice)
    require([choice.probe(side,v) for side in ('row','col') for v in spec[1:]]
            == [True,False,False]*2,"adjacency selection")
    if t<=9:
        require(realize(t)==20*t*t+12*t-3,"edge census")
    return dict(t=t,both=choice.cost,one=choice.row_only)


if __name__=="__main__":
    print(json.dumps(dict(planner=PIN,small=small_low(),
                          low=[low_family(t) for t in (*range(3,10),10**35)]),
                     sort_keys=True,separators=(',',':')))
