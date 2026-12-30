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
        row["variant"]=m.IDS[arm]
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
        p,n,k,b=(row[k] for k in ("predicate","n","g","b"))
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
    for arm in m.NEW:
        counts_by_arm=tables[arm]
        blob=encoded(counts_by_arm)
        need(data.parse(blob,arm,"trace",1)[0]==counts_by_arm,"exact staged work")
        for row in counts_by_arm:
            p,n,k,b=(row[key] for key in ("predicate","n","g","b"))
            backend,width = m.route(arm,n,k,b)
            if row["singleton_frame"] or row["regular_frame"]:
                width = 0
            need(row["stage_width"] == width,"stage enabled")
            batches=sum((min(n-pos,1<<b)+width-1)//width
                        for pos in range(0,n,1<<b)) if width else 0
            need(row["stage_batches"] == batches,"window count")
            need(p in graph and backend in m.BASE,"policy")
    counter_checks(tables, data)
    schedule_checks(tables, data)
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
    print(r.binary(dict(negative=FAILED,predicates=len(data.selected),scope=data.key,
                        stage=verdict["stage2048"]["all"],joint=verdict["joint"]["all"])).decode(),end="")


def counter_checks(tables, data):
    target = next(r for r in tables["stage256"] if r["stage_width"])
    one = a.Assignment.__new__(a.Assignment)
    one.__dict__ = data.__dict__.copy()
    one.selected = [x for x in data.selected if x[0] == target["predicate"]]
    one.parse(encoded([target]),"stage256","trace",1)
    for key in (*m.STAGE, "scratch_bytes", "fields", "inverse_words", "straddles"):
        bad = target | {key: target[key]+1}
        rejects(one.parse,encoded([bad]),"stage256","trace",1)
    need(len(r.jobs("mini")) == 38 and len(r.jobs("trace")) == 9, "campaign")
    n = 1 << 26
    for width in (256,2048):
        arm = "hybrid"+str(width)
        for x,y,b,k in ((n,n//4-1,18,("joint",width)), (n,n//4,18,("guard",0)),
                        (n,n//4+1,18,("joint",0)), (n-1,1,18,("guard",0)),
                        (n,1,17,("guard",0))):
            need(m.route(arm,x,y,b) == k,"hybrid boundary")
        need(m.route("simple",n,1,18) == ("guard",0), "simple sparse")
        need(m.route("simple",n,n,18) == ("joint",0), "simple dense")
    expected = ["guard","simple","hybrid256","hybrid2048"]
    need([j[1] for j in r.jobs("time")] == expected+expected[::-1],"primary")


def schedule_checks(tables, data):
    # Preserve exact ties, very large losses, zeros within a pass and tiny wins.
    for stage, order in m.TIMING.items():
        timed = {}
        for name,arm,mode,passes,fault in r.jobs(stage):
            need(mode == "time" and passes == 2 and fault is None, "timing job")
            rows = []
            for i in (0,1):
                for j,record in enumerate(tables[arm]):
                    row = {k:0 if k in a.COSTS else v for k,v in record.items()}
                    ns = 0 if j == 0 else (10**10 if arm == order[-1] and j == 1 else 1)
                    row.update({"pass":i, "ns":ns, "pass_ns":2*10**10})
                    rows.append(row)
            raw=encoded(rows)
            timed[name]=data.parse(raw,arm,mode,passes)
            rejects(data.parse,raw,"scan",mode,passes)
            rejects(data.parse,raw,arm,mode,1)
        output,losses=report.timing(stage,timed)
        need(len(losses.splitlines())==1+4*(len(order)-1), "loss ledger")
        last = output[order[-1]+"_vs_"+order[0]]
        need(last["pass_and_kernel_wins_of_four"]==0 and
             last["leg0/first"]["all"]["added_ns"]==10**10-1, "large loss")


if __name__ == "__main__":
    main()
