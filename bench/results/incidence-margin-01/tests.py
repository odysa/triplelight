"""Tiny known-edge controls. The miniature stage tapes exist only in this process."""
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))

from common import (ARMS, CLOCKS, CONTROL, FIELDS, SEG, canonical, digest, encode,
                    line, manifest, need, pack, schedule, table, unpack)
import geometry
import release
import replay


def reject(call,*args):
    try:
        call(*args)
    except ValueError:
        return
    raise AssertionError("mutation accepted by "+call.__name__)


def toys():
    yield {(0,0)}
    yield {(1,1),(0,1),(2,1),(0,0),(0,2),(2,0)}
    yield {(i,0) for i in range(256)}
    # Both defect states in each direction. Same margins, different answers.
    high = {(i,j) for i in range(3) for j in range(3)}|{(0,3),(3,0),(4,4)}
    yield high
    yield high-{(1,1),(4,4)}|{(1,4),(4,1)}
    # Low construction specialized from the source packet, t=3.
    outer = {(i,j) for i in range(18) for j in range(18) if min(i,j)<6}
    fringe = {(i,j) for i in (6,7) for j in range(6,13)}|{(6,14),(6,15),(7,16),(7,17)}
    low = outer|fringe|{(j,i) for i,j in fringe}|{(13,13)}
    yield low
    yield low-{(6,6),(13,13)}|{(6,13),(13,6)}
    # Two disjoint variable windows, one best in each direction.
    yield {(i,int(j)) for i,labels in enumerate(("0123457","0123567","01236","0123467",
                                                  "0123","012","3","023")) for j in labels}


def specimen(i,edges):
    row,col = (Counter(e[side] for e in edges) for side in range(2))
    text,axes = [],[]
    for label,items in (("R",row),("C",col)):
        axis = sorted(Counter(items.values()).items(),reverse=True)
        axes.append(axis)
        text.extend((i,label,d,n) for d,n in axis)
    f = geometry.Frame(i,*axes)
    truth = sum(row[x]*col[y] for x,y in edges)
    control = (*f.stats,truth)
    f.control(control)
    # Examine actual arcs. Isolate forced prefixes by removing every free rectangle.
    rank = sorted(row,key=row.get,reverse=True)
    intersections = forced_reads = defects = residual = free = row_reads = col_reads = 0
    for _,s,t,kind,a,b in f.rules:
        if kind=="forced":
            continue
        left = set(rank[s:t])
        right = {y for y in col if s<col[y]<t}
        def select(side,d,pivot):
            if kind in ("row","col"):
                return kind==side and d!=pivot
            return d<pivot if kind=="high" else d>pivot
        paid_r = {x for x in left if select("row",row[x],a)}
        paid_c = {y for y in right if select("col",col[y],b)}
        unseen = 0
        for x,y in edges:
            r,c = x in paid_r,y in paid_c
            row_reads += int(r)
            col_reads += int(c)
            if x in left and y in right:
                free += 1
                unseen += int(not (r or c))
                intersections += int(r and c)
            else:
                forced_reads += int(r or c)
        residual += unseen
        if kind=="high":
            defects += len(left-paid_r)*len(right-paid_c)-unseen
        if kind=="low":
            defects += unseen
    mixed = dict(duplicates=intersections,residual=residual,defects=defects,r_read=row_reads,c_read=col_reads,
                 forced_base=len(edges)-free,forced_seen=forced_reads)
    f.defects("mixed",mixed)
    return table(text),f,control,mixed


def observation(f,ref,mixed,arm):
    i,n,r,c,rs,cs,_,_,a,b,ans = ref
    q = f.work[arm]
    state = dict.fromkeys(FIELDS,0)
    state.update(frame=i,n=n,rows=r,cols=c,answer=ans,r_single=rs,c_single=cs,r_sq=a,c_sq=b,
                 uniform=f.cost["uniform"],local=f.cost["local"],r_read=q.row,c_read=q.col,
                 row_bytes=f.row_bytes,col_bytes=f.col_bytes,cursor_bytes=128,
                 forced_seen=q.forced_seen,residual=q.residual,forced_base=0 if arm.startswith("full") else f.forced)
    if arm=="mixed":
        state.update(mixed)
    for k in ("r","c"):
        if not state[k+"_read"]:
            continue
        if k=="c" and i==0:
            state["implicit"] = state["c_read"]
        else:
            state[k+"_data"] = 1
            state[k+"_fetched"] = 8
    return state


def receipt(i):
    return dict(budget_s=900,killed=False,exit=0,user_us=3,system_us=1,minor=2,major=0,
                peak_bytes=128+i,started_ns=i*20000,ended_ns=i*20000+10000+i)


def tiny(source=None):
    cases = [specimen(i,e) for i,e in enumerate(toys())]
    hist = b"frame\tside\tdegree\tcount\n"+b"".join(x[0] for x in cases)
    refs = [c[2] for c in cases]
    entries = [c[1] for c in cases]
    k = len(entries)
    n = sum(r[1] for r in refs)
    inputs = {"hist.tsv":hist,"control.tsv":table([CONTROL,*refs])}
    for arm in ARMS:
        values = [observation(f,r,m,arm) for _,f,r,m in cases]
        inputs["trace-"+arm+".tsv"] = table([FIELDS,*(d.values() for d in values)])
    for i,(key,arm) in enumerate(schedule("time")):
        rows = [(j,1,2,3,4,(i+j)%5) for j in range(k)]
        inputs["time-"+key+".tsv"] = table([["frame",*CLOCKS],*rows])
    plans = replay.planning(entries,hist,k,n)
    policy = plans["policy.tsv"]
    pins = dict(hist=None,trace=None,time=None,plan=digest(plans["summary.json"]))
    info = dict(stages=pins,rejections=[])
    for stage in ("hist","trace","time"):
        files = dict(worker=[10,"1"*64,512],seg=[*SEG,512])
        procs = dict(worker=receipt(0))
        if stage!="hist":
            files.update(policy=[len(policy),digest(policy),512])
            procs = {key:receipt(i) for i,(key,_) in enumerate(schedule(stage))}
        info[stage] = dict(files=files,admission_ns=15,rehash_ns=14,processes=procs)
    # Supply synthetic global counts and mint synthetic seals within this isolated test only.
    saved = replay.K,replay.N,replay.R,replay.C,replay.Stage
    class Issuer(replay.Stage):
        def seal(self,reg,report,pin):
            members = self.data|{"registration.json":encode(reg),"report.json":encode(report)}
            pins[self.key] = digest(manifest(members))
            super().seal(reg,report,pins[self.key])
    try:
        replay.K,replay.N,replay.R,replay.C = k,n,sum(r[2] for r in refs),sum(r[3] for r in refs)
        replay.Stage = Issuer
        first = replay.restore(info,inputs)[0]
        replay.Stage = saved[-1]
        tapes,products = release.derive(canonical(encode(info)),{key:unpack(pack(x)) for key,x in inputs.items()})
        need(first==tapes and tapes["plan"]==plans,"tape restoration")
        stats = canonical(products["summary.json"])
        need(tuple(stats["planning"][key] for key in ("high","low","high_missing","low_present"))==
             (2,2,1,1),"defect detection")
        need(stats["planning"]["savings"]==dict(saved_global_class=509,saved_tight_cuts=93,
                                                   saved_local=1,saved_mixed=14),"logical decomposition")
        need(len(products["pairs.tsv"].splitlines())==1+8*k and len(stats["effects"])==8 and
             any(x["fewer_entries_more_bytes"] for x in stats["effects"]) and
             any(x["fewer_entries_more_ns"] for x in stats["effects"]),"all signs retained")
        need(1<len(products["losses.tsv"].splitlines())<1+8*k,"loss filtering")
        key = "time-00-full-row.tsv"
        drift = inputs[key].replace(b"0\t1\t2",b"0\t1\t3",1)
        need(drift!=inputs[key],"clock mutation")
        reject(replay.restore,info,inputs|{key:drift})
        for stage in ("trace","plan","hist","time"):
            reject(replay.restore,info|dict(stages=pins|{stage:"a"*64}),inputs)
        if source:
            compare(source,hist,plans,cases,k,n)
    finally:
        replay.K,replay.N,replay.R,replay.C,replay.Stage = saved
    _,f,ref,m = cases[3]
    d = observation(f,ref,m,"mixed")
    for key in ("answer","r_read","c_read","row_ns","forced_base","r_desc","r_fetched",
                "implicit","duplicates","defects","row_bytes","col_bytes","residual"):
        reject(replay.validate_trace,f,ref,tuple((d|{key:d[key]+1}).values()),"mixed")
    reject(f.control,(*ref[:-1],f.hi+1))
    reject(f.control,(*ref[:-1],f.lo-1))
    reject(replay.process,receipt(1)|dict(exit=1))
    reject(replay.process,receipt(1)|dict(killed=True))
    reject(replay.process,receipt(1)|dict(peak_bytes=(8<<30)+1))
    return first,info


def compare(source,hist,plans,cases,k,n):
    root = release.source(source,release.SOURCE_PIN)
    sys.path[:0] = [str(root/p) for p in ("margin1261","marginreal1264/hist","marginreal1264/exec")]
    import solve
    import verify
    policy,costs,totals = solve.policies(hist,k,n)
    need(plans["policy.tsv"]==policy and plans["costs.tsv"]==costs and
         canonical(plans["summary.json"])["totals"]==totals,"archived solver")
    for _,f,r,m in cases:
        for arm in ARMS:
            verify.reconcile(observation(f,r,m,arm),dict(zip(CONTROL,r,strict=True)),f.cost,arm)


def failures():
    def attempt(member):
        data = manifest({"failure.json":b"{}",member:b""})
        return dict(stage="hist",seal=digest(data),error="ValueError",manifest=data.decode("ascii"))
    good = attempt("worker.rc")
    release.validate_refusal(good)
    reject(release.validate_refusal,attempt("private-name"))
    reject(release.validate_refusal,good|dict(stage="time"))
    reject(release.validate_refusal,good|dict(error="unrecognized"))
    reject(release.validate_refusal,good|dict(seal="0"*64))
    reject(release.derive,dict(rejections=[good,good]),{})


def exhaustive():
    for mask in range(1,512):
        specimen(0,{divmod(x,3) for x in range(9) if mask&(1<<x)})
    a = geometry.Frame(0,[(1,300000000)],[(1,300000000)])
    need(a.lo==a.hi==300000000 and a.cost["mixed"]==0,"no vertex expansion")
    reject(geometry.Frame,0,[(3,2),(1,1)],[(3,2),(1,1)])
    reject(geometry.Frame,0,[(1,2)],[(1,1)])
    reject(geometry.Frame,0,[(3,1)],[(3,1)])
    for bad in ([(0,"R",1,1)],[(1,"R",1,1),(1,"C",1,1)],[(0,"R",1,1),(0,"R",2,1),(0,"C",1,3)],
                [(0,"C",1,1),(0,"R",1,1)],[(0,"R",1,0),(0,"C",1,1)],[(0,"R","01",1),(0,"C",1,1)]):
        reject(list,geometry.frames(b"frame\tside\tdegree\tcount\n"+table(bad),1))


if __name__=="__main__":
    need(len(sys.argv)<=2,"usage tests.py [source-packet]")
    tiny(*sys.argv[1:])
    exhaustive()
    failures()
    print("OK 511 bitmaps, 8 stage fixtures, mutations"+(", archived solver and gate" if len(sys.argv)==2 else ""))
