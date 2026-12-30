"""Offline checks independent of the pipe decoder and SPARQL executor."""
from base64 import b64decode, b64encode
from pathlib import Path
import re

import enrollment as p
from enrollment import require
import live
import residency
import traces
import prepare
import contract
from traces import route


def unpack(encoded,cap):
    raw = b64decode(encoded,validate=True)
    require(len(raw)<=cap and b64encode(raw).decode()==encoded,"oversize or bad frame")
    return raw


def check_http(sent,port,q):
    chunks = [unpack(x,4096) for x in sent]
    require(len(chunks)==2 and chunks[1]==q and chunks[0].endswith(b"\r\n\r\n"),"HTTP request mapping")
    lines = chunks[0][:-4].decode("ascii").split("\r\n")
    require(lines[0]=="POST /sparql HTTP/1.1","HTTP operation")
    fields = p.unique([line.split(": ",1) for line in lines[1:]])
    expected = {"Host":f"127.0.0.1:{port}","Content-Length":str(len(q)),
                "Content-Type":"application/sparql-query","Accept":"application/sparql-results+json",
                "Connection":"close"}
    require(all(fields.get(k)==v for k,v in expected.items()),"HTTP headers")


def start(plan,job,rec,log):
    launch = rec["launch"]
    scratch = str(p.folder(Path(plan["root"]),job["slot"])/"scratch")
    require(launch==live.launch(plan,job,scratch,launch["port"]) and rec["starts"]==1,"wrong launch")
    require(rec["exe"]==p.program(plan,job)["sha"],"wrong executable")
    proof = unpack(rec["ready"],4096)
    if job["api"]=="http":
        check_http(rec["initial"],launch["port"],p.COUNT)
        expected = dict(type="literal",value=str(p.N),datatype="http://www.w3.org/2001/XMLSchema#integer")
        require(rec["count"]["status"]=="ok" and
                p.parse(proof)=={"head":{"vars":["n"]},"results":{"bindings":[{"n":expected}]}},"HTTP count")
        # Incidence calls serve_snapshot directly. Only the V5 loader
        # emits a timing line before entering the shared server.
        opened = (b"" if p.layout(job["arm"])=="seg" else
                  rb"opened disk snapshot "+re.escape(p.store(plan,job).encode())+rb" in [0-9]+\.[0-9]{2}s\n")
        header = (opened+rb"optimizer statistics: off\nserving SPARQL at http://127\.0\.0\.1:"+
                  str(launch["port"]).encode()+rb"/sparql\n")
        if job["phase"]=="diag":
            log = b"".join(x for x in log.splitlines(keepends=True) if not x.startswith(b"plan_trace "))
        require(re.fullmatch(header,log),"HTTP startup or statistics")
    else:
        require(proof==f"ready {p.N}\n".encode() and not rec["initial"] and not log,"native startup")


def response(api,port,call,data):
    body = unpack(call["body"],65536)
    header = unpack(call["header"],128)
    result = call["result"]
    status = result["status"]
    require(result["start"]==1,"untracked restart")
    if api=="http":
        require(not header,"HTTP native header")
        check_http(call["request"],port,data)
        if status in ("memory_limit","timeout","storage_error","syntax","unsupported","error"):
            code = result["http_status"]
            mapped = {400:"syntax",500:"storage_error",501:"unsupported"}.get(code,"error")
            if code==503:
                if body==b"query timed out":
                    mapped = "timeout"
                if body.startswith(b"query needs more memory than its budget"):
                    mapped = "memory_limit"
            require(mapped==status,"HTTP classification")
        if status=="ok":
            require("http_status" not in result or result["http_status"]==200,"HTTP success")
    else:
        require([unpack(x,4096) for x in call["request"]]==[data+b"\n"],"native request mapping")
        if not result.get("aborted"):
            found = re.fullmatch(rb"([a-z_]+) ([0-9]+) ([0-9]+) ([0-9]+)\n",header)
            require(found,"malformed native frame")
            token,ns,rows,n = found.groups()
            require(token.decode()==status and int(n)==len(body) and int(ns)==result[api+"_ns"],"native frame")
            field = "id_rows" if api=="ids" else "owned_rows"
            require(int(rows)==result.get(field,0),"native row count")
    return body


def answer(body,ref):
    doc = p.parse(body)
    fields = ["x1","x2","x3"]
    require(set(doc)=={"head","results"} and set(doc["head"])=={"vars"} and
            sorted(doc["head"]["vars"])==fields and set(doc["results"])=={"bindings"},"projection")
    items = doc["results"]["bindings"]
    require(type(items) is list and len(items)==p.page_size(ref),"wrong page length")
    rows = []
    for item in items:
        require(set(item)==set(fields),"missing or extra binding")
        for val in item.values():
            require(set(val)=={"value","type"} and val["type"]=="uri" and type(val["value"]) is str,"term")
        rows.append([item[k]["value"] for k in fields])
    exact = [r["page_first"] for r in ref["pages"] if rows==r["rows"]]
    bags = [r["page_first"] for r in ref["pages"] if sorted(rows)==sorted(r["rows"])]
    return dict(columns=doc["head"]["vars"],rows=len(rows),order=p.digest(p.wire(rows)),
                bag=p.digest(p.wire(sorted(rows))),roles=exact,bag_roles=bags)


def trace(job,ref,raw):
    lines = raw.decode().splitlines()
    if job["phase"]=="timed":
        require(not raw,"stderr during timing")
        return {}
    require(all(line.startswith("plan_trace ") for line in lines),"unexpected diagnostic log")
    hits = [x for x in lines if x.startswith("plan_trace strategy=factor-page ")]
    require(len(hits)<=1,"duplicate page trace")
    if not hits:
        return dict(active=False)
    fields = p.unique([tok.split("=",1) for tok in hits[0].split(" | ")[0].split()[1:]])
    for k,v in fields.items():
        if re.fullmatch("[0-9]+",v):
            fields[k] = int(v)
    return dict(active=True,**fields)


def verify_path(job,ref,row,strict=False):
    if job["phase"]!="diag":
        return
    t = row["trace"]
    mode = p.ARMS[job["arm"]]
    require(t["active"]==(mode is not None),"activation mismatch")
    if not mode:
        require(not any(k.startswith("page_") for k in t),"unexpected page trace on off arm")
        return
    require(t["strategy"]=="factor-page" and t["page_mode"]==mode and t["fused"]=="slice-project-bgp"
            and t["cardinality"]=="page" and t["patterns"]==2 and t["in"]==1,"wrong page strategy")
    require(t["out"]==row["rows"] and t["page_first"] in row["roles"] and
            t["page_skipped"]==min(ref["offset"],ref["total"]),"wrong rank or skip")
    for name in ("page_runs","page_inner_ranges","page_allocations","page_rank_ids","page_rank_reads"):
        p.integer(t[name],0,(1<<63)-1)
    require(t["page_rank_ids"]<=row["rows"] and (t["page_rank_reads"]==0)==(t["page_rank_ids"]==0),
            "rank coverage")
    if "order" in t:
        require(t["order"] in ("0,1","1,0") and int(t["order"][0])==t["page_first"],"preflight plan order")
    traces.verify_provider(t,mode,ref,job["arm"])
    if mode not in ("profile","suffix"):
        require(not any(k.startswith(("page_profile_","page_merge_")) for k in t),
                "unexpected profile trace on this arm")
    if mode in ("profile","suffix"):
        for key in ("page_merge_runs","page_merge_rows","page_merge_retired"):
            p.integer(t[key],0,(1<<63)-1)
        require(t["page_merge_retired"] in (0,1),"retirement")
        for field in ("bytes","hits","points","build_reads"):
            p.integer(t["page_profile_"+field],0,(1<<64)-1)
        complete = p.integer(t["page_profile_complete"],0,1)
        require(("page_profile_total" in t)==bool(complete),"profile certification marker")
        if complete:
            require(t["page_profile_total"]==ref["total"],"profile cardinality mismatch")
        require(t["page_profile_bytes"]%8==0 and
                t["page_profile_hits"]+t["page_profile_points"]<=t["page_runs"],"profile counters")
    traces.verify_suffix(t,mode,ref,strict)


def calls(job):
    return job["warmup"]+job["calls"]


def detail(job,index):
    return dict(slot=job["slot"],case=job["case"],api=job["api"],phase=job["phase"],arm=job["arm"],
                cache=job["cache"],block=job["block"],index=index,warmup=index<job["warmup"],
                valid=False,status="unissued")


def blocked(job,why):
    return dict(slot=job["slot"],job=job,ok=False,blocked=why,errors=[why],
                details=[detail(job,i) for i in range(calls(job))])


def visit(plan,job,ref,q,call,log,port,row,prior):
    result = call["result"]
    mode = job["api"]
    ns = result.get(mode+"_ns")
    wall = result["wall_ns"]
    row.update(status=result["status"],wall_ns=wall,api_ns=ns,http_status=result.get("http_status"),
               trace=trace(job,ref,log))
    require(p.digest(q)==job["sent"]==call["sent"],"bad request id")
    raw = response(mode,port,call,q)
    row.update(body=p.digest(raw),bytes=len(raw))
    require(row["status"]=="ok","worker "+row["status"])
    require(0<ns<=wall<=call["end"]-call["begin"] and
            wall<=(plan["limits"]["timeout"]+plan["limits"]["grace"])*10**9,"clock or deadline")
    row.update(answer(raw,ref))
    contract.check_answer(job,row)
    require(row["roles"],"no matching page orientation")
    if mode!="http":
        require(result["id_rows" if mode=="ids" else "owned_rows"]==row["rows"],"native row count")
    verify_path(job,ref,row,plan["require_suffix_counters"])
    contract.check_route(job,row)
    if prior is not None:
        row["same_order"] = row["order"]==prior.get("order")
        row["same_bag"] = row["bag"]==prior.get("bag")
        row["same_body"] = row["body"]==prior.get("body")
        require(row["same_order"] and row["same_bag"] and row["same_body"]
                and row["columns"]==prior.get("columns"),
                "changed since diagnosis")
    row["valid"] = True


def inspect(plan,job,case,ref,rec,log,prior=None):
    errors = rec["exceptions"].copy()
    require(rec["slot"]==job["slot"] and rec["log_sha"]==p.digest(log),"receipt mapping")
    base = dict(slot=job["slot"],job=job,details=[],errors=errors,elapsed_ns=rec["done"]-rec["begin"])
    for key in ("exit","rss_bytes","user_us","system_us","input_blocks","output_blocks",
                "major_faults","minor_faults","scratch_peak","samples","monitor_error",*residency.USAGE):
        if key in rec:
            base[key] = rec[key]
    if rec.get("exit")!=(-15 if job["api"]=="http" else 0):
        errors.append("unexpected exit")
    if not rec["scratch_empty"] or rec.get("monitor_error"):
        errors.append("scratch or monitor")
    if len(rec["calls"])!=calls(job):
        errors.append("incomplete dispatch")
    catch = (IndexError,KeyError,ValueError,TypeError,OverflowError,RecursionError)
    try:
        base["preparation"] = rec["hooks"]["before"]
        prepare.check(job,base["preparation"])
        require(base["preparation"]["dt"] <= rec["start"] - rec["begin"], "cache clock")
    except catch as exc:
        errors.append("cache "+str(exc))
    pos = rec.get("ready_end",0)
    prev = rec.get("ready_ns",0)
    try:
        require(rec["begin"]<=rec["start"]<prev<=rec["end"]<=rec["done"] and pos<=len(log),"worker clocks")
        require(rec["rss_bytes"]>0 and rec["samples"]>0,"resource counters")
        start(plan,job,rec,log[:pos])
        base.update(startup_ns=prev-rec["start"],worker_ns=rec["end"]-rec["start"])
    except catch as exc:
        errors.append("startup "+str(exc))
    for i in range(calls(job)):
        row = detail(job,i)
        base["details"].append(row)
        if i>=len(rec["calls"]):
            continue
        c = rec["calls"][i]
        row["status"] = c.get("result",{}).get("status","exception")
        row["exchange_ns"] = c.get("end",0)-c.get("begin",0)
        row["gap_ns"] = c.get("begin",0)-prev
        try:
            require(prev<=c["begin"]<c["end"]<=rec["end"] and pos<=c["stderr_end"]<=len(log),"call window")
            segment = log[pos:c["stderr_end"]]
            if job["phase"]=="diag":
                row["factor"] = traces.capture(segment)
            visit(plan,job,ref,p.query(case),c,segment,rec["launch"]["port"],row,prior)
        except catch as exc:
            row["error"] = str(exc)
            errors.append(f"call {i} "+type(exc).__name__+" "+str(exc))
        prev,pos = c.get("end",prev),c.get("stderr_end",pos)
    if pos!=len(log):
        errors.append("late stderr")
    if rec["calls"]:
        base["call_span_ns"] = rec["calls"][-1]["end"]-rec["calls"][0]["begin"]
    base["ok"] = not errors
    return base
