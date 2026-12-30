"""Per-frame replay against admitted weighted answers and exact full-list prices."""
from hashlib import sha256
import re
from sealed import need, load, validate

ARMS = ("full-row","uniform","mixed","local","full-col")
CONTROLS = "frame n rows cols r_single c_single r_max c_max r_sq c_sq answer".split()
COSTS = "frame edges row_mode col_mode row_only col_only uniform local mixed forced variable corners".split()
FIELDS = ("frame n rows cols answer r_single c_single r_sq c_sq uniform local "
          "r_read c_read implicit duplicates forced_seen forced_base residual defects "
          "r_desc r_data r_fetched c_desc c_data c_fetched row_bytes col_bytes cursor_bytes "
          "margin_ns setup_ns row_ns col_ns finish_ns").split()
CLOCKS = FIELDS[-5:]
PATTERN = re.compile(rb"(?:0|[1-9][0-9]{0,38})(?:\t(?:0|[1-9][0-9]{0,38}))*\n")


def table(path,fields,count,h=None):
    need(0<path.stat().st_size<=16<<20,"TSV bound")
    with path.open("rb") as file:
        need(file.readline()==("\t".join(fields)+"\n").encode(),"TSV schema")
        for i in range(count):
            row=file.readline(2048)
            need(PATTERN.fullmatch(row),"canonical line "+str(i))
            vals=row.rstrip(b"\n").split(b"\t")
            need(len(vals)==len(fields) and int(vals[0])==i,"TSV order")
            if h is not None:
                h.update(b"\t".join(vals[:-5])+b"\n")
            yield dict(zip(fields,map(int,vals),strict=True))
        need(file.read(1)==b"","trailing data")


def truth(folder,reg):
    k=reg["frames"]
    refs=list(table(folder/"control.tsv",CONTROLS,k))
    costs=list(table(folder/"costs.tsv",COSTS,k))
    for f,c in zip(refs,costs,strict=True):
        n=f["n"]
        need(n==c["edges"] and 0<c["edges"] and 0<f["cols"]<=n and 0<f["rows"]<=n and
             max(f["r_sq"],f["c_sq"])<=f["answer"]<=n*n,"frame coverage")
        need(c["mixed"]<=c["local"]<=c["uniform"]==min(c["row_only"],c["col_only"]) and
             max(c["row_only"],c["col_only"],c["row_mode"],c["col_mode"])<=n and
             c["corners"]<=c["variable"] and (c["mixed"]<c["local"])==bool(c["corners"]) and
             c["forced"]+2*c["variable"]<=f["rows"],"solver prices")
    sums={name:sum(c[name] for c in costs) for name in COSTS[1:]}
    need(sums["edges"]==reg["edges"],"edges")
    if reg["kind"]=="real":
        need(load(folder/"summary.json")["totals"]==sums,"solver totals")
        need([sum(f[name] for f in refs) for name in ("rows","cols")]==[825288511,369686747],
             "global margins")
    extra=dict(local_better=sum(c["local"]<c["uniform"] for c in costs),
               mixed_better=sum(c["mixed"]<c["local"] for c in costs),
               mixed_zero=sum(c["mixed"]==0 for c in costs),
               mixed_ties=sum(c["mixed"]==c["local"] for c in costs))
    return refs,costs,dict(prices=sums,frames=extra)


def reconcile(d,f,c,arm):
    n=f["n"]
    r,b=d["r_read"],d["c_read"]
    full=arm.startswith("full-")
    need(all(d[k]==f[k] for k in FIELDS[:9]) and d["uniform"]==c["uniform"] and
         d["local"]==c["local"],"weight or margin mismatch")
    need(r+b==(n if full else c[arm]) and d["implicit"] in (0,b) and
         d["duplicates"]<=min(r,b) and d["forced_seen"]<=r+b and d["forced_base"]<=n and
         d["defects"]<=c["corners"] and
         r+b+d["forced_base"]+d["residual"]==n+d["duplicates"]+d["forced_seen"],"mass identity")
    if full:
        need(r==(n if arm=="full-row" else 0) and not any(d[k] for k in FIELDS[14:19]),"full")
    if arm=="uniform":
        need(r==(c["uniform"] if c["row_only"]<=c["col_only"] else 0),"orientation")
    if arm!="mixed":
        need(not d["defects"] and not d["duplicates"],"unexpected mixed effects")
    for side,m in (("r",r),("c",b-d["implicit"])):
        desc,words,fetched=(d[side+"_"+s] for s in ("desc","data","fetched"))
        need(desc%2==0 and desc<=2*m and words<=2*m and fetched%8==0 and
             8*(desc+words)<=fetched<=4096*(desc+words),"sparse accounting")
    base=f["cols"]+12*((f["cols"]+63)//64)
    need(d["row_bytes"]==12*((n+63)//64)+4 and d["cursor_bytes"]<=16384 and
         base<=d["col_bytes"]<=base+4*max(4,2*(n//256)),"arena size")


def sweep(folder,reg,key,arm,refs,costs,forced,observations):
    process=load(folder/(key+".rc"))
    validate(process,reg["budget"])
    need((folder/(key+".err")).stat().st_size==0,"unexpected diagnostic")
    h=sha256()
    totals=dict.fromkeys(FIELDS[1:],0)
    peak=0
    rows=table(folder/(key+".tsv"),FIELDS,reg["frames"],h)
    for d,f,c in zip(rows,refs,costs,strict=True):
        try:
            reconcile(d,f,c,arm)
        except ValueError as e:
            raise ValueError(f"{key} frame {d['frame']} {e}") from e
        if not arm.startswith("full-"):
            need(forced.setdefault(d["frame"],d["forced_base"])==d["forced_base"],"forced drift")
        peak=max(peak,d["row_bytes"]+d["col_bytes"]+d["cursor_bytes"])
        observations.append((d["r_read"]+d["c_read"],d["r_fetched"]+d["c_fetched"],
                             sum(d[k] for k in CLOCKS)))
        for k in totals:
            totals[k]+=d[k]
    phase=sum(totals[k] for k in CLOCKS)
    wall=process["ended_ns"]-process["started_ns"]
    need(phase<=wall and (phase>0)==(reg["stage"]=="time"),"clocks")
    return dict(arm=arm,key=key,work=h.hexdigest(),totals=totals,process=process,
                wall_ns=wall,phase_ns=phase,max_lookup_cursor_bytes=peak,
                probes=totals["r_read"]+totals["c_read"],
                fetched=totals["r_fetched"]+totals["c_fetched"])


def differences(panel,timed):
    """All-frame paired signs including zero-cost or tied frames."""
    report={}
    metrics=("probes","fetched","phase_ns") if timed else ("probes","fetched")
    for arm in ARMS:
        if arm=="mixed":
            continue
        signs={}
        for j,label in enumerate(metrics):
            diffs=[a[j]-b[j] for a,b in zip(panel["mixed"],panel[arm],strict=True)]
            signs[label]=dict(lower=sum(x<0 for x in diffs),equal=diffs.count(0),
                              higher=sum(x>0 for x in diffs),delta=sum(diffs))
        report[arm]=signs
    return report
