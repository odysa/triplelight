"""Recover the exact four-stage inventories and check all deterministic counters."""
from hashlib import sha256
from io import BytesIO

from common import (ANS, AUDIT, C, CLOCKS, COMPARE, CONTROL, COST, EXEC, FIELDS, HIST,
                    K, MIB, MOMENTS, N, R, SEAL, SEG, digest, encode, line, manifest,
                    need, rows, schedule, valid)
import geometry

PROC = "budget_s killed started_ns exit peak_bytes user_us system_us minor major ended_ns".split()


def process(rc):
    need(set(rc)==set(PROC) and rc["killed"] is False and
         all(type(v) is int and v>=0 for k,v in rc.items() if k!="killed"),"Darwin process fields")
    elapsed = rc["ended_ns"]-rc["started_ns"]
    need(rc["budget_s"]==900 and rc["exit"]==0 and 0<elapsed<=900*10**9 and
         0<rc["peak_bytes"]<=8<<30,"process ceiling or refusal")
    return elapsed


class Stage:
    def __init__(self,key,info,policy=None):
        self.key = key
        files = info["files"]
        need(set(files)==({"worker","seg","policy"} if policy else {"worker","seg"}),"admission files")
        for extent,mark,blocks in files.values():
            valid(mark)
            need(type(extent) is int and extent>0 and type(blocks) is int and blocks>=0 and
                 blocks%512==0,"admitted bytes")
        if policy:
            need(files["policy"][:2]==[len(policy),digest(policy)],"admitted policy")
        self.binary = files["worker"][1]
        need(files["worker"][0]<=32*MIB and files["seg"][:2]==SEG,"admission identity")
        self.pre,self.post = [dict(files=files,ns=info[k]) for k in ("admission_ns","rehash_ns")]
        need(all(type(r["ns"]) is int and r["ns"]>0 for r in (self.pre,self.post)),"registration times")
        self.procs = info["processes"]
        self.data = {"admission.json":encode(self.pre),"rehash.json":encode(self.post)}
        for job,rc in self.procs.items():
            process(rc)
            self.data[job+".rc"] = encode(rc)

    def seal(self,reg,report,pin):
        self.data["registration.json"] = encode(reg)
        self.data["report.json"] = encode(report)
        body = manifest(self.data)
        need(digest(body)==valid(pin),self.key+" stage differs from external commitment")
        self.data[SEAL] = body


def planning(entries,hist,frame_count=K,edge_count=N):
    policy = BytesIO()
    costs = BytesIO()
    policy.write(b"frame\ts\tt\tkind\trow\tcol\n")
    costs.write(line(COST))
    totals = dict.fromkeys(COST[1:],0)
    for frame in entries:
        for rule in frame.rules:
            policy.write(line(rule))
        costs.write(line(frame.cost.values()))
        for k in totals:
            totals[k] += frame.cost[k]
    need(len(entries)==frame_count and totals["edges"]==edge_count,"plan coverage")
    a,b = policy.getvalue(),costs.getvalue()
    record = dict(histogram=digest(hist),policy=digest(a),costs=digest(b),totals=totals)
    return {"policy.tsv":a,"costs.tsv":b,"summary.json":encode(record)}


def histogram(info,hist,control,entries,refs,cursors,pin):
    stage = Stage("hist",info)
    need(set(stage.procs)=={"worker"},"histogram supervisor")
    reg = dict(protocol="margin-01",kind="real",kit=HIST,binary=stage.binary,seg=SEG,
               timeout=900,control=[ANS,AUDIT])
    moments = BytesIO()
    moments.write(line(MOMENTS))
    for ref,cur in zip(refs,cursors,strict=True):
        need(0<=cur<=16384,"histogram cursor budget")
        moments.write(line([*ref[:-1],cur]))
    totals = dict(predicates=len(refs),triples=sum(f[1] for f in refs),buckets=sum(e.buckets for e in entries),
                  peak_buckets=max(e.buckets for e in entries),rows=sum(f[2] for f in refs),
                  columns=sum(f[3] for f in refs),answer=sum(f[-1] for f in refs))
    need(tuple(totals[k] for k in ("predicates","triples","rows","columns"))==(K,N,R,C),"graph coverage")
    report = dict(stage="histogram",complete=True,totals=totals,kind="real",kit=HIST,
                  admission_ns=stage.pre["ns"],rehash_ns=stage.post["ns"],process=stage.procs["worker"],
                  hist=digest(hist),control=digest(control),hist_bytes=len(hist))
    stage.data.update({"hist.tsv":hist,"control.tsv":control,"moments.tsv":moments.getvalue()})
    stage.seal(reg,report,pin)
    return stage.data,report


def validate_trace(frame,ref,values,arm):
    d = dict(zip(FIELDS,values,strict=True))
    n = ref[1]
    expected = (ref[0],n,*ref[2:4],ref[-1],*ref[4:6],*ref[8:10],frame.cost["uniform"],frame.cost["local"])
    need(values[:11]==expected and not any(values[-5:]),"trace answer, shape or clock")
    frame.defects(arm,d)
    need(d["implicit"] in (0,d["c_read"]) and d["r_read"]+d["c_read"]<=n,"entry count")
    for side,price in (("r",d["r_read"]),("c",d["c_read"]-d["implicit"])):
        desc,words,fetched = (d[side+"_"+k] for k in ("desc","data","fetched"))
        need(desc%2==0 and desc<=2*price and words<=2*price and fetched%8==0 and
             8*(desc+words)<=fetched<=4096*(desc+words),"packed words or fetch budget")
    need(d["row_bytes"]==frame.row_bytes and d["col_bytes"]==frame.col_bytes and
         d["cursor_bytes"]<=16384,"lookup capacity")
    return d


def traces(inputs,entries,refs):
    out = {}
    for _,arm in schedule("trace"):
        records = rows(inputs["trace-"+arm+".tsv"],FIELDS,len(entries))
        out[arm] = [validate_trace(e,f,v,arm) for e,f,v in zip(entries,refs,records,strict=True)]
    for i in range(len(entries)):
        full = out["full-col"][i]
        for arm,data in out.items():
            d = data[i]
            need(d["implicit"]==(d["c_read"] if full["implicit"] else 0),
                 "identity mapping changed")
            need(d["cursor_bytes"]==full["cursor_bytes"],"cursor capacity drift")
            for side,baseline in (("r","full-row"),("c","full-col")):
                for kind in ("desc","data","fetched"):
                    col = side+"_"+kind
                    need(d[col]<=out[baseline][i][col],"read outside full orientation")
    return out


def readings(data,clock):
    return [(d["r_read"]+d["c_read"],d["r_fetched"]+d["c_fetched"],sum(t))
            for d,t in zip(data,clock,strict=True)]


def sweep(key,arm,rc,trace,clocks,timed):
    output = BytesIO()
    output.write(line(FIELDS))
    work = sha256()
    totals = [0]*(len(FIELDS)-1)
    peak = 0
    for d,t in zip(trace,clocks,strict=True):
        v = (*tuple(d.values())[:-5],*t)
        output.write(line(v))
        work.update(line(v[:-5]))
        peak = max(peak,d["row_bytes"]+d["col_bytes"]+d["cursor_bytes"])
        for j,x in enumerate(v[1:]):
            totals[j] += x
    sums = dict(zip(FIELDS[1:],totals,strict=True))
    phase = sum(totals[-5:])
    elapsed = process(rc)
    need((phase>0)==timed and phase<=elapsed,"frame clock containment")
    run = dict(arm=arm,key=key,work=work.hexdigest(),totals=sums,process=rc,
               wall_ns=elapsed,phase_ns=phase,max_lookup_cursor_bytes=peak,
               probes=sums["r_read"]+sums["c_read"],fetched=sums["r_fetched"]+sums["c_fetched"])
    return run,output.getvalue()


def signs(values):
    return dict(lower=sum(x<0 for x in values),equal=values.count(0),higher=sum(x>0 for x in values),
                delta=sum(values))


def differences(panel,timed):
    result = {}
    for arm in COMPARE:
        delta = [(x[0]-y[0],x[1]-y[1],x[2]-y[2]) for x,y in zip(panel["mixed"],panel[arm],strict=True)]
        result[arm] = {}
        for j,k in enumerate(("probes","fetched","phase_ns") if timed else ("probes","fetched")):
            result[arm][k] = signs([d[j] for d in delta])
    return result


def execution(stage,info,inputs,refs,entries,facts,previous,prior_pin,current_pin):
    trial = Stage(stage,info,facts["policy.tsv"])
    trial.data.update(facts)
    order = schedule(stage)
    timed = stage=="time"
    ids = [key for key,_ in order]
    need(set(ids)==set(trial.procs),"worker order")
    reg = dict(protocol="margin-postings-01",stage=stage,kind="real",kit=EXEC,binary=trial.binary,
               trace=prior_pin,tables={k:digest(v) for k,v in facts.items()},budget=900,
               frames=K,edges=N,seg=SEG,order=ids)
    if timed:
        need(previous["registration"]|dict(stage=stage,trace=prior_pin,order=ids)==reg,"trace continuity")
    work = previous["work"].copy() if timed else {}
    runs,delta,panel,clocksets = [],[],{},[{}]
    for key,arm in order:
        if timed:
            raw = rows(inputs["time-"+key+".tsv"],["frame",*CLOCKS],len(entries))
            clock = [row[1:] for row in raw]
        else:
            clock = [(0,)*5]*len(entries)
        clocksets[-1][arm] = clock
        rc = trial.procs[key]
        if runs:
            need(runs[-1]["process"]["ended_ns"]<=rc["started_ns"],"process overlap")
        r,data = sweep(key,arm,rc,refs[arm],clock,timed)
        trial.data[key+".tsv"] = data
        trial.data[key+".err"] = b""
        need(work.setdefault(arm,r["work"])==r["work"],"deterministic counter drift")
        runs.append(r)
        panel[arm] = readings(refs[arm],clock)
        if len(panel)==5:
            delta.append(differences(panel,timed))
            panel.clear()
            clocksets.append({})
    prices = {k:sum(f.cost[k] for f in entries) for k in COST[1:]}
    stats = dict(local_better=sum(f.cost["local"]<f.cost["uniform"] for f in entries),
                 mixed_better=sum(f.cost["mixed"]<f.cost["local"] for f in entries),
                 mixed_zero=sum(f.cost["mixed"]==0 for f in entries),
                 mixed_ties=sum(f.cost["mixed"]==f.cost["local"] for f in entries))
    report = dict(registration=reg,pre=trial.pre,post=trial.post,work=work,runs=runs,mixed_minus=delta,
                  prices=prices,frames=stats)
    trial.seal(reg,report,current_pin)
    return trial.data,report,clocksets[:-1]


def restore(metadata,inputs):
    pins = metadata["stages"]
    hist,control = inputs["hist.tsv"],inputs["control.tsv"]
    records = list(rows(control,CONTROL,K))
    entries = []
    for ref,margins in zip(records,geometry.frames(hist,K),strict=True):
        frame = geometry.Frame(ref[0],*margins)
        frame.control(ref)
        entries.append(frame)
    plan = planning(entries,hist,K,N)
    need(digest(plan["summary.json"])==valid(pins["plan"]),"plan summary pin")
    data = traces(inputs,entries,records)
    cursors = [d["cursor_bytes"] for d in data["mixed"]]
    hist_files,hist_report = histogram(metadata["hist"],hist,control,entries,records,cursors,pins["hist"])
    facts = plan|{"control.tsv":control,"hist.json":hist_files["report.json"],"hist.sha256":hist_files[SEAL]}
    tr,tr_report,_ = execution("trace",metadata["trace"],inputs,data,entries,facts,None,None,pins["trace"])
    tm,tm_report,clocks = execution("time",metadata["time"],inputs,data,entries,facts,tr_report,pins["trace"],pins["time"])
    files = dict(hist=hist_files,plan=plan,trace=tr,time=tm)
    reports = dict(hist=hist_report,trace=tr_report,time=tm_report)
    return files,reports,entries,data,clocks
