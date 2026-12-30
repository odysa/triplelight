"""Separately exercise the reference solver's optional per-piece witnesses."""
from collections import Counter
from pathlib import Path
from itertools import product
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from crosscheck import core, synthetic, binary, solver
from oracle import Projection, require


def vector(x):
    return (x,) if type(x) is int else x


def check(data, weights, rp, cp, plan, stats):
    paid_rows=set()
    paid_cols=set()
    all_rows=set()
    all_cols=set()
    variable=0
    for bits in data.worlds:
        variable |= bits^data.worlds[0]

    def cells(rows,cols):
        return sum(1<<(i*data.n+j) for i,j in product(rows,cols))

    for part in plan.parts:
        r,c=set(part.R),set(part.C)
        u,v=part.u,part.v
        require(len(part.R)==len(r) and len(part.C)==len(c) and r and c,"empty or duplicated axis")
        require(u<=r and v<=c and not all_rows&r and not all_cols&c,"overlapping or invalid axes")
        all_rows.update(r)
        all_cols.update(c)
        paid_rows.update(r-u)
        paid_cols.update(c-v)
        require(sum(rp[i] for i in r-u)+sum(cp[j] for j in c-v)==part.price,"piece price")
        variable ^= cells(r,c)
        stats[part.mode]+=1
        if part.mode=="add":
            if u and v:
                a,b=min(u),min(v)
                for i,j in product(u,v):
                    args=(weights[i][j],weights[a][b],weights[i][b],weights[a][j])
                    require(all(x+y==z+w for x,y,z,w in zip(*map(vector,args),strict=True)),
                            "nonadditive certificate")
        else:
            require(part.mode in ("high","low"),"mode")
            interior=cells(u,v)
            for world in data.worlds:
                defects=(~world if part.mode=="high" else world)&interior
                require(defects.bit_count()<=1,"too many defects")
    require(variable==0,"free rectangles differ from variable cells")
    require(paid_rows==set(plan.rows) and paid_cols==set(plan.cols),"lists differ")
    require(sum(p.price for p in plan.parts)==plan.price,"price differs")


def main(args):
    path,digest,suite=args
    api=solver(path,digest)
    stats=Counter()
    for name,r,c,rp,cp,weights,batch in dict(core=core,synthetic=synthetic,binary=binary)[suite]():
        data=Projection(r,c)
        plans=[api.matrix(r,c,rp,cp,weights)]
        if batch is not None:
            left=tuple(zip(*(a for a,b in batch),strict=True))
            right=tuple(zip(*(b for a,b in batch),strict=True))
            for engine in ("cuts","splits","auto"):
                plans.append(api.batch(r,c,rp,cp,left,right,engine=engine))
        for plan in plans:
            stats["plans"]+=1
            check(data,weights,rp,cp,plan,stats)
    print(suite,dict(sorted(stats.items())))


if __name__=="__main__":
    main(sys.argv[1:])
