"""Offline tests only. No worker, benchmark, images or remote data."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import gate as g
from gate import a,m,r,f,report,probe,need

FAILED = 0


def rejects(fn,*args):
    global FAILED
    try:
        fn(*args)
    except (ValueError,TypeError,OverflowError):
        FAILED+=1
        return
    raise AssertionError("accepted mutation")


def counts(data,arm):
    names=a.HEADER
    rows=[]
    for p,n,k,total,b in data.selected:
        row=dict(zip(names[:10],(0,p,n,k,total,b,0,0,data.heap,data.catalog),strict=True))
        work=m.expected(p,data.graph[p],b,data.shifts[p],arm)
        row.update({k:work[k] for k in a.COSTS})
        row["variant"]=m.VARIANTS.index(arm)+1
        rows.append(row)
    return rows


def encoded(rows):
    return m.tsv(a.HEADER,([r[k] for k in a.HEADER] for r in rows))


def main():
    files,ledger,graph=g.pilot()
    data=a.Assignment(ledger,files["truth.tsv"],files["geometry.tsv"],graph)
    tables={arm:counts(data,arm) for arm in m.VARIANTS}
    a.paired(tables,tables)
    verdict,_=report.trace(tables,tables["guard"])
    anchors=tables["anchors"]
    old=tables["guard"]
    # Reconstruct sampled E truth across all tiny eligible frames.
    for i,(row,guard) in enumerate(zip(anchors,old,strict=True)):
        p,n,k,b=(row[l] for l in ("predicate","n","g","b"))
        q=m.ceildiv(n,1 << b)
        _,stride,ss,sf,es,ef=data.geometry[p]
        for variant in m.BASE+m.FACTORS:
            a.trace(variant,tables[variant][i],guard,data.geometry[p])
        if q<=1:
            continue
        inbound=m.Counter(y for x,y in graph[p])
        ends=[]
        for y in sorted(inbound):
            ends.append(inbound[y]+(ends[-1] if ends else 0))
        need(probe.axis(f.axis(ends,data.shifts[p]),k)==ends,"E decode")
        pred=probe.predict(ends,q,b,stride,guard)
        a.cost_equal(p,"sentinel",row,pred,probe.CHECKED)
    boundary=next(i for i,row in enumerate(old) if row["predicate"]==(1<<60)+48)
    need(report.logical(anchors[boundary],"span")==report.logical(old[boundary],"span")+8
         and report.logical(anchors[boundary],"fetches")<report.logical(old[boundary],"fetches"),
         "lost adverse case")
    joint=tables["joint"]
    truth=encoded(joint)
    parsed=data.parse(truth,"joint","trace",1)[0]
    need(parsed==joint,"exact trace")
    rejects(data.parse,truth,"guard","trace",1)
    rejects(data.parse,truth,"joint","time",1)
    rejects(data.parse,b"","joint","trace",1)
    rejects(data.parse,truth[:-1],"joint","trace",1)
    rejects(data.parse,truth.replace(b"\n0\t",b"\n00\t",1),"joint","trace",1)
    rejects(data.parse,truth.replace(b"\n0\t",b"\n0\t0\t",1),"joint","trace",1)
    rejects(data.parse,truth.replace(b"\n0\t",b"\r\n0\t",1),"joint","trace",1)
    for k in a.HEADER:
        row=joint[0].copy()
        row[k]+=1
        raw=encoded([row])+truth.split(b"\n",2)[2]
        rejects(data.parse,raw,"joint","trace",1)
    timed={}
    for leg in (0,1):
        for arm in ("joint","guard"):
            rows=[]
            for i in (0,1):
                for record in tables[arm]:
                    row={k:0 if k in a.COSTS else value for k,value in record.items()}
                    row.update({"pass":i,"ns":1+int(arm=="guard"),"pass_ns":5000+2000*int(arm=="guard")})
                    rows.append(row)
            raw=encoded(rows)
            timed[f"leg{leg}-{arm}"]=data.parse(raw,arm,"time",2)
            rejects(data.parse,raw,"joint" if arm=="guard" else "guard","time",2)
            rejects(data.parse,raw,"joint","time",1)
    summary,losses=report.timing(timed)
    need(summary["pass_and_kernel_wins_of_four"]==4 and len(losses.splitlines())==1,"timing")
    job=r.jobs("time")[0]
    spec=r.binary(r.launch(job))
    rc=dict(start_ns=101,end_ns=104,elapsed_ns=3,status=0,timeout=False,user_s=0.,system_s=0.,
            rss_bytes=1,major_faults=0,minor_faults=0)
    r.validate(job,spec,rc,100,b"fake",b"")
    for k,v in [("rss_bytes",True),("start_ns",1),("status",False),("timeout",0),
                ("user_s",-1.0),("end_ns",102),("elapsed_ns",4),("minor_faults",1.0)]:
        rejects(r.validate,job,spec,rc|{k:v},100,b"fake",b"")
    rejects(r.validate,job,spec,rc,105,b"fake",b"")
    for job in r.jobs("mini"):
        fault=job[-1]
        if fault:
            spec=r.binary(r.launch(job))
            bad=rc|{"status":1}
            head=b"" if fault=="extent" else ("\t".join(a.HEADER)+"\n").encode()
            error=f'Error: "{r.FAULTS[fault]}"\n'.encode()
            r.validate(job,spec,bad,100,head,error)
            rejects(r.validate,job,spec,bad,100,head+b"1",error)
            rejects(r.validate,job,spec,bad,100,head,b"Error: unrelated\n")
    need(r.jobs("time")==[
        ["leg0-guard","guard","time",2,None],["leg0-joint","joint","time",2,None],
        ["leg1-joint","joint","time",2,None],["leg1-guard","guard","time",2,None]],"assignment")
    print(r.binary(dict(negative=FAILED,predicates=len(data.selected),scope=data.key,
                        effects=verdict["effects"],joint=verdict["joint"]["all"])).decode(),end="")


if __name__=="__main__":
    main()
