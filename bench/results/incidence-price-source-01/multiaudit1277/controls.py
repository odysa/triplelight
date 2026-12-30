"""Exact fixed-plan controls and scope of the shortcuts."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from oracle import Projection, run, require
from crosscheck import core


def local():
    for name,r,c,rp,cp,weights,batch in core():
        data=Projection(r,c)
        out=data.optimum(weights,rp+cp)
        print(name,out["optimum"],out["valid_count"],len(out["plans"]))
        exact={"pivot":1,"arbitrary-additive":0,"cancellation-vector":2,
               "cancellation-scalar":0,"local-partitions":0,"one-missing":4,
               "one-present":2,"joint-classes":2,"zero-prices":0}
        if name in exact:
            require(out["optimum"]==exact[name],(name,out))


def scope():
    req=dict(rows=[1,1],columns=[1,1],prices=[1]*4,batch=[([0,2],[0,2])])
    require(run(req)["optimum"]==1,"integral control")
    require(run(dict(req,moduli=[4]))["optimum"]==0,"zero divisor")
    mixed=dict(rows=[1,1],columns=[1,1],prices=[1,2,3,4],
               scores=[[(0,0),(0,0)],[(0,0),(4,3)]])
    require(run(dict(mixed,moduli=[4,3]))["optimum"]==0,"mixed exact zeros")
    require(run(dict(mixed,moduli=[4,2]))["optimum"]==1,"mixed nonzero")
    for r,c in (([],[]),([0,0],[]),([],[0])):
        require(run(dict(rows=r,columns=c,prices=[1]*(len(r)+len(c)),
                         scores=[[] for _ in r]))["optimum"]==0,"empty dimension")
    print("integer, modular, product-group and empty controls passed")


if __name__=="__main__":
    local()
    scope()
