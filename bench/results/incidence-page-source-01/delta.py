"""Lossless projections against the companion traces. All tables use frame order."""
import gzip
from io import BytesIO

from release import MAX, need

ARMS="direct page rank mixed local uniform".split()
RAW="frame n rows cols answer r_single c_single r_sq c_sq uniform local".split()
WORK=("r_read c_read implicit duplicates forced_seen forced_base residual defects "
      "r_desc r_data c_desc c_data").split()
PAID="pages bytes selected selected_bytes shared cross bank_bytes".split()
PANEL=("uniform_bytes local_bytes mixed_bytes rank_bytes page_bytes metadata "
       "metadata_bytes active start stop classes corners").split()
THRESHOLDS="choice row col".split()
CLOCKS="margin_ns setup_ns row_ns col_ns finish_ns".split()
PIVOTS={"page","rank"}


def pack(raw):
    result=BytesIO()
    with gzip.GzipFile(filename="",mode="wb",fileobj=result,mtime=0,compresslevel=6) as f:
        f.write(raw)
    return result.getvalue()


def unpack(data):
    with gzip.GzipFile(fileobj=BytesIO(data)) as f:
        raw=f.read(MAX+1)
    need(len(raw)<=MAX,"expansion limit")
    return raw


def line(fields):
    return ("\t".join(map(str,fields))+"\n").encode("ascii")


def rows(blob,fields,n):
    f=BytesIO(blob)
    need(f.readline(8192)==line(fields),"schema")
    for i in range(n):
        raw=f.readline(8192)
        values=raw[:-1].split(b"\t")
        need(raw.endswith(b"\n") and len(values)==len(fields) and
             all(0<len(v)<=39 and v.isdigit() and (v==b"0" or v[0]!=48) for v in values)
             and int(values[0])==i,"unsigned canonical frame")
        yield dict(zip(fields,map(int,values),strict=True))
    need(f.read(1)==b"","trailing row")


def combine(columns,n):
    iters={k:rows(b,h,n) for k,(b,h) in columns.items()}
    for group in zip(*iters.values(),strict=True):
        yield dict(zip(iters,group,strict=True))


def fields(arm):
    return PAID+WORK+THRESHOLDS if arm in PIVOTS else PAID


def projection(trial):
    need(trial.check.PANEL==PANEL and trial.check.CLOCKS==CLOCKS,"frozen panel")
    pairs=trial.schedule("time")
    pages=["frame",*PANEL]+[a+"_"+k for a in ARMS for k in fields(a)]
    time=["frame"]+[a+"_"+k for a,b in pairs for k in CLOCKS]
    return pages,time


def compact(trial,trace,timed,n=8604):
    panel,clock=projection(trial)
    head=trial.check.HEAD
    old=trial.base.check.FIELDS
    first,second=BytesIO(),BytesIO()
    first.write(line(panel))
    second.write(line(clock))
    sources={a:(trace[key+".tsv"],head) for key,a in trial.schedule("trace") if a!="raw"}
    for i,g in enumerate(combine(sources,n)):
        values=[i]+[g["page"][k] for k in PANEL]
        first.write(line(values+[g[a][k] for a in ARMS for k in fields(a)]))
    jobs={key:(timed[key+".tsv"],old if a=="raw" else head)
          for key,a in trial.schedule("time")}
    for i,g in enumerate(combine(jobs,n)):
        second.write(line([i]+[g[key][k] for key in jobs for k in CLOCKS]))
    return first.getvalue(),second.getvalue()


def expand(row,baseline,arm):
    profile=baseline[arm if arm in ("uniform","local") else "mixed"].copy()
    if arm=="raw":
        return profile
    known={"direct":0,"uniform":1,"local":2,"mixed":3}
    profile.update(choice=known.get(arm),row=0,col=0)
    profile.update({k:row[arm+"_"+k] for k in fields(arm)})
    profile.update({k:0 if arm=="direct" else row[k] for k in PANEL})
    profile["predicted_bytes"]=0 if arm=="direct" else profile["bytes"]
    profile["predicted_entries"]=0 if arm=="direct" else profile["r_read"]+profile["c_read"]
    return profile


def recover(trial,base,pages,time,n=8604):
    headers=projection(trial)
    old,head=trial.base.check.FIELDS,trial.check.HEAD
    inputs={"panels":(pages,headers[0]),"clock":(time,headers[1])}
    inputs.update({a:(base[k+".tsv"],old) for k,a in trial.base.schedule("trace")
                   if a in ("uniform","local","mixed")})
    streams={}
    for stage in ("trace","time"):
        for key,a in trial.schedule(stage):
            cols=old if a=="raw" else head
            f=BytesIO()
            f.write(line(cols))
            streams[stage,key]=(f,cols,a)
    for group in combine(inputs,n):
        profiles={a:expand(group["panels"],group,a) for a in ["raw",*ARMS]}
        for (stage,key),(f,cols,a) in streams.items():
            row=profiles[a]
            if stage=="time":
                row=row|{k:group["clock"][key+"_"+k] for k in CLOCKS}
            f.write(line(row[k] for k in cols))
    return {phase:{k+".tsv":v[0].getvalue() for (stage,k),v in streams.items() if stage==phase}
            for phase in ("trace","time")}
