"""Independent known-edge controls, including high, low, forced and disjoint pieces."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
import sys

HERE=Path(__file__).resolve().parent
PACK="97395d7553d5504c165e7ff8cee6a6abe96e667e0b3c57dd779f0466c7822bbf"


def need(test,msg):
    if not test:
        raise ValueError(msg)


def high():
    for mask in range(1,512):
        yield [(i,j) for i in range(3) for j in range(3) if mask>>(3*i+j)&1]
    for t in (3,4,17,65,257):
        edges=[(i,j) for i in range(t) for j in range(t)]+[(0,t),(t,0),(t+1,t+1)]
        yield edges
        base=set(edges)
        base.remove((1,1));base.remove((t+1,t+1));base.add((1,t+1));base.add((t+1,1))
        yield list(base)
    yield [(i//8,(i*883)%7001) for i in range(32768)]
    yield [(i,0) for i in range(20000)]
    yield [(0,i) for i in range(20000)]
    yield [(i,j) for i,d in enumerate(range(256,0,-1)) for j in range(d)]


# Low corner construction from marginaudit1262/examples.py.
def low():
    from random import Random
    rng=Random(1264)
    for t in [3,4,5,9,20,33,64]:
        n,f=6*t,2*t
        boundary=4*t+1
        exterior={(i,j) for i in range(n) for j in range(n) if i<f or j<f}
        top={(i,j) for i in (f,f+1) for j in range(f,boundary)}
        top.add((boundary,boundary))
        for j in range(boundary+1,n):
            top.add((f+int(j>=5*t+1),j))
        edges=exterior | top | {(j,i) for i,j in top}
        yield list(edges)
        edges.remove((boundary,boundary))
        edges.remove((f,f))
        edges.add((f,boundary))
        edges.add((boundary,f))
        yield list(edges)
    for _ in range(1024):
        m,n=rng.randrange(1,24),rng.randrange(1,24)
        edges=[(i,j) for i in range(m) for j in range(n) if rng.randrange(2)]
        if edges: yield edges


def multi():
    from random import Random
    rng=Random(1264)
    for h in range(128):
        yield [(i,j) for i in range(16) for j in range(16) if
               (i<8 and j<8) or ((i<8 or j<8) and rng.randrange(2))]


def generate(folder,packing,solver):
    need(sha256((packing/"pack.py").read_bytes()).hexdigest()==PACK, "packing source")
    sys.path[:0]=[str(packing),str(solver),str(HERE.parent/"hist")]
    import pack
    import solve
    import checks
    import tiny
    folder.mkdir(mode=0o700)
    graphs=[]
    refs=[]
    rows=[checks.tsv(checks.HIST.split())]
    groups=[("tiny",(e for p,mode,e in tiny.source())),("high",high()),("low",low()),("multi",multi())]
    suites=["first\tend\tsuite"]
    for name,seq in groups:
        first=len(graphs)
        for raw in seq:
            i=len(graphs)
            graph=sorted(set(raw))
            n=len(graph)
            graphs.append((i,n,b"".join(pack.encode(i,graph,n>=128))))
            r,c=Counter(x for x,y in graph),Counter(y for x,y in graph)
            refs.append((*checks.stats(i,Counter(r.values()),Counter(c.values())),
                         sum(r[x]*c[y] for x,y in graph)))
            for side,axis in (("R",r),("C",c)):
                for d,v in sorted(Counter(axis.values()).items(),reverse=True):
                    rows.append(checks.tsv((i,side,d,v)))
        suites.append(f"{first}\t{len(graphs)}\t{name}")
    hist=b"".join(rows)
    policy,costs,total=solve.policies(hist,len(graphs),sum(n for i,n,raw in graphs))
    need(len(graphs)==1764 and total["corners"]==24, "coverage")
    files={"hist.tsv":hist,"policy.tsv":policy,"costs.tsv":costs,
           "control.tsv":checks.encode_control(refs),"graph.seg":pack.image(graphs),
           "suites.tsv":("\n".join(suites)+"\n").encode()}
    for key,data in files.items():
        with (folder/key).open("xb") as f:
            f.write(data)
        print(sha256(data).hexdigest(),key)
    print(total)


if __name__=="__main__":
    generate(*(Path(s).resolve() for s in sys.argv[1:]))
