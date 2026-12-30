"""Check a trusted one-file priced solver against actual posting projections."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import sys
import types

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from oracle import Projection, products, require, subset_sums
from symbolic import margins


def solver(path,digest):
    path=Path(path)
    require(path.is_file() and not path.is_symlink(),"expected one regular solver file")
    source=path.read_bytes()
    require(sha256(source).hexdigest()==digest,"solver digest mismatch")
    module=types.ModuleType("_priced_exact_audit")
    module.__file__=str(path.resolve())
    sys.modules[module.__name__]=module
    exec(compile(source,module.__file__,"exec"),module.__dict__)
    return module


def case(name,r,c,rp,cp,matrix=None,batch=None):
    if batch is not None:
        matrix=products(r,c,batch)
    require(matrix is not None,"missing score")
    return name,tuple(r),tuple(c),tuple(rp),tuple(cp),matrix,batch


def core():
    r=(1,1,1)
    x=(0,1,2)
    p=(1,11,17)
    yield case("pivot",r,r,p,(2,19,23),[[9,0,0],[0,0,0],[0,0,0]])
    yield case("arbitrary-additive",r,r,p,p,[[11*i-17*j for j in x] for i in x])
    yield case("zero-prices",r,r,(0,7,0),(5,2,0),[[i*j+int(i==2*j) for j in x] for i in x])
    yield case("vector",r,r,p,p,[[((i-j)**2,-(i+j),7*j-i,i*j) for j in x] for i in x])
    yield case("repeated",r,r,p,p,batch=[((0,1,1),(0,1,1))])
    a=(0,1)
    b=(1,0)
    z=(1,1)
    yield case("cancellation-vector",z,z,(2,3),(5,7),batch=[(a,a),(a,b)])
    yield case("cancellation-scalar",z,z,(2,3),(5,7),[[0,0],[1,1]])
    yield case("huge-integers",z,z,(2**117,2**117+1),(2**118,2**129),
               [[2**91,-2**94],[12,7]])
    yield case("already-fixed",(3,1,0),(1,2,1),(0,2,1),(8,3,1),
               [[(i+j,i*j) for j in x] for i in x])
    yield case("all-empty",(0,0),(0,0,0),(5,1),(1,3,2),[[1,3,2],[0,5,7]])
    yield case("thin",(2,),(1,0,1),(8,),(0,7,0),[[1,2,3]])
    # The two independent off-diagonal pieces need opposite orientations.
    h=(3,3,1,1)
    w=(7,7,1,2)
    yield case("local-partitions",h,h,h,h,batch=[(w,w)])
    yield case("forced-exterior",h,h,(1,4,7,8),(4,1,8,7),
               [[(i*j,int(i==j),j-3*i) for j in range(4)] for i in range(4)])
    h=(4,3,3,1,1)
    yield case("one-missing",h,h,h,h,batch=[(h,h),((1,7,8,11,12),(4,2,9,1,3))])
    l=(4,1,1,1,1)
    yield case("one-present",l,l,(1,6,7,8,9),(1,7,8,9,10),batch=[(range(5),range(5))])
    # Enough dimensions to exercise the automatic cut selection.
    yield case("auto-cuts",r,r,p,p,batch=[((u,-u,1),(u%3,1,u%4)) for u in range(8)])
    # One different decision for each coordinate of a shared two-sided optimum.
    yield case("joint-classes",r,r,(1,10,10),(10,10,1),
               batch=[((4,0,0),(3,9,1)),((6,5,7),(8,8,1))])


def synthetic():
    for m,n in ((2,2),(2,3),(3,3),(3,4),(4,3),(4,4)):
        for offset,(r,c,_) in enumerate(margins(m,n)):
            # Move labels, messages and prices into deliberately unsorted orders.
            r=r[1:]+r[:1]
            c=c[::-1]
            p=tuple((i*3+offset)%7 for i in range(m))
            q=tuple((j*5+offset+2)%11 for j in range(n))
            key=f"free-{m}-{n}-{offset}"
            s=[[(i*j+offset, ((i+1)*(j+3)+offset)%5, -int(i==j)) for j in range(n)]
               for i in range(m)]
            yield case(key+"-matrix",r,c,p,q,s)
            pairs=[(tuple((i*(d+1)+offset)%3-1 for i in range(m)),
                    tuple((j*(2*d+1)+offset)%4-2 for j in range(n)))
                   for d in range(1+offset%4)]
            yield case(key+"-batch",r,c,p,q,batch=pairs)


def binary():
    for offset,(r,c,_) in enumerate(margins(3,3)):
        for mask in range(512):
            scores=[[(mask>>(3*i+j))&1 for j in range(3)] for i in range(3)]
            yield case(f"binary-{offset}-{mask}",r,c,(0,2,9),(3,7,4),scores)


    # Exhaust the equality patterns of two ordered rank-one coordinates
    # on each labeled side. A 3-set has five possible set partitions.
    axis=((0,0,0),(0,0,1),(0,1,0),(0,1,1),(0,1,2))
    labels=[(a,b) for a in axis for b in axis]
    for offset,(r,c,_) in enumerate(margins(3,3)):
        for u,first in enumerate(labels):
            for v,second in enumerate(labels):
                yield case(f"partitions-{offset}-{u}-{v}",r,c,
                           (u%5,5,11),(7,3,1+v%7),batch=[first,second])


def verify(api,key,r,c,rp,cp,weights,batch):
    data=Projection(r,c)
    answers=data.evaluate(weights)
    prices=subset_sums(rp+cp,int.__add__)
    valid=data.valid(answers)
    price=min(prices[k] for k in valid)
    methods=[]
    if api is not None:
        methods.append(("matrix",api.matrix(r,c,rp,cp,weights)))
        if batch is not None:
            left=[tuple(a[i] for a,b in batch) for i in range(len(r))]
            right=[tuple(b[j] for a,b in batch) for j in range(len(c))]
            for engine in ("cuts","splits","auto"):
                result=api.batch(r,c,rp,cp,left,right,engine=engine)
                methods.append((engine,result))
            require(len({out.price for _,out in methods})==1,(key,"engine disagreement",methods))
    for method,out in methods:
        paid=0
        for selected,length,shift in [(out.rows,len(r),0),(out.cols,len(c),len(r))]:
            require(type(selected) is tuple and all(type(i) is int and 0<=i<length for i in selected)
                    and selected==tuple(sorted(set(selected))),(key,method,"invalid list indices",selected))
            paid+=sum(1<<(i+shift) for i in selected)
        require(type(out.price) is int and out.price==prices[paid],(key,method,"price mismatch",out))
        if paid not in valid:
            raise ValueError((key,method,"indistinguishable counterexample",out,data.conflict(paid,answers)))
        require(out.price==price,(key,method,"suboptimal",out,price,
                                  next(k for k in valid if prices[k]==price)))
    return dict(cases=1,completions=len(data.worlds),plans=len(data.visible),valid=len(valid),
                price_sum=price,solver_calls=len(methods))


def main(args):
    path,digest,suite,*parts=args
    api=None if path=="-" and digest=="-" else solver(path,digest)
    tests={"core":core,"synthetic":synthetic,"binary":binary}[suite]
    start,stop=(map(int,parts) if parts else (0,10**9))
    require(0<=start<stop,"bad half-open interval")
    totals=Counter()
    witness=sha256()
    for j,spec in enumerate(tests()):
        if j>=stop:
            break
        if j<start:
            continue
        metrics=verify(api,*spec)
        totals.update(metrics)
        witness.update(json.dumps([spec[0],metrics],sort_keys=True).encode()+b"\n")
    require(bool(totals["cases"]),"empty interval")
    if parts:
        require(totals["cases"]==stop-start,"interval outside suite")
    print(json.dumps(dict(suite=suite,solver=digest,start=start,stop=start+totals["cases"],
                          counters=totals,summary=witness.hexdigest()),sort_keys=True))


if __name__=="__main__":
    main(sys.argv[1:])
