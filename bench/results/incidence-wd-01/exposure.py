"""Coverage by observed attempts for the original four-sweep public protocol."""
from collections import Counter
from hashlib import sha256
import csv
import gzip
import json
from pathlib import Path
import re
import sys

KIT = "8c63ec4a3773ef1a6e6709301afe7a02494d8086dde7637b3b6a463d645a8a63"
ELIGIBLE = "580d19c5811d0d9c6d37185b9ecf5e596e614e2c010b7bed1bfd367fba20964b"
QUERIES = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
N = 2658
SCHEDULE = [("ids","v5"),("ids","seg"),("http","seg"),("http","v5")]
ATTEMPT = set("""ok timeout memory_limit unsupported syntax storage_error unexpected_result
error oversized_rows oversized_bytes invalid_answer unsupported_bnode client_timeout
transport_error""".split())
START = {"startup_failure","startup_timeout"}
UNKNOWN = {"exception","interrupted"}
GUARD = {"monitor_error","scratch_limit","disk_floor"}
HALT = GUARD | {"exception","startup_cap","interrupted","recovered"}
AUTHORITIES = {"v3":1249,"hdt":16,"none":1392,"hdt_refusal":1}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def pin(text):
    need(type(text) is str and re.fullmatch("[0-9a-f]{64}", text), "expected SHA-256")
    return text


def number(x):
    return type(x) is int and 0 <= x < 1 << 64


def dist(values):
    values = sorted(values)
    n = len(values)
    result = {"n":n,"sum":sum(values)}
    for p in (50,95,99):
        if n:
            result["p"+str(p)] = values[(n*p+99)//100-1]
    return result


def clocks(rows):
    # Both clocks have the same base population. Some exchanges have no API clock.
    return {k:dist(r[k] for r in rows if r.get(k) is not None) for k in ("wall_ns","native_ns")}


def grade(r):
    if r["status"] != "ok":
        return "incomplete"
    return next((key if r[key]=="match" else "mismatch" for key in ("primary","secondary")
                 if r[key] != "unverified"), "unverified")


def verify_row(r, pos, slot, ref, mode):
    status, issued = r["status"], r["issued"]
    need((r["position"],r["case"],r["sweep"])==(pos,ref["case"],slot),"case identity")
    need(status in ATTEMPT|START|UNKNOWN|{"unissued"} and issued is (status in ATTEMPT),
         "attempt classification")
    need(r["delivery_unknown"] is (status in UNKNOWN) and r["guard"] in GUARD|{None},
         "control classification")
    abort = status in {"client_timeout","transport_error"} or (
        status=="oversized_bytes" and mode=="http")
    need(r["aborted"] is abort and (r["worker_exit"] is None or type(r["worker_exit"]) is int),
         "read abort")
    if issued:
        need(number(r["wall_ns"]) and number(r["call_ns"]) and r["wall_ns"]<=r["call_ns"],
             "request clock")
        need(r["wire_status"] in ATTEMPT and (r["wire_status"]==status or status in (
            "invalid_answer","unsupported_bnode","oversized_rows")), "wire classification")
        if r["native_ns"] is not None:
            need(number(r["native_ns"]) and r["native_ns"]<=r["wall_ns"], "API clock")
        if abort:
            need(r["native_ns"] is None, "native clock on aborted read")
        if status == "oversized_rows":
            if mode == "http":
                need(r["wire_status"]=="ok" and r["observed_rows"]>100000,"HTTP body row cap")
            else:
                need(r["reported_rows"]>100000,"embedded row cap")
        if status == "oversized_bytes" and mode == "ids":
            need(0<=r["reported_rows"]<=100000,"embedded byte cap")
    else:
        need("wall_ns" not in r and r["native_ns"] is None, "invented query latency")
    if "start" in r:
        need(number(r["start"]) and r["start"]>0, "worker reference")
    if "call_ns" in r:
        need(number(r["call_ns"]), "driver clock")
    if status == "ok":
        need(number(r["rows"]) and r["rows"]<=100000 and number(r["answer"])
             and number(r["native_ns"]) and r["wire_status"]=="ok", "partial success")
        for name, source in (("primary","v3"),("secondary","hdt")):
            possible = {"match","mismatch"} if ref["authority"]==source else {"unverified"}
            need(r[name] in possible, "authority grade")
    else:
        need(r["rows"] is r["answer"] is None and r["primary"]==r["secondary"]=="incomplete",
             "graded failure")
    if status=="unissued":
        need(r["reason"] in HALT, "tail reason")


def census(rows, rec, refs, slot):
    mode, layout = SCHEDULE[slot]
    for i,(r,q) in enumerate(zip(rows,refs,strict=True),1):
        verify_row(r,i,slot,q,mode)
    n = len(rows)
    disposition = rec["outcome"]
    need(disposition in HALT|{"complete"},"invalid outcome")
    status = Counter(r["status"] for r in rows)
    attempts = [r for r in rows if r["issued"]]
    ok = [r for r in attempts if r["status"]=="ok"]
    tail = status["unissued"]
    unknown = sum(status[k] for k in UNKNOWN)
    startup = sum(status[k] for k in START)
    need(n == len(attempts)+tail+unknown+startup, "assignment identity")
    # Recovery can interrupt padding of an existing halt. Check the logged
    # prefix and the recovery-generated suffix independently.
    written = rec["written"]
    need(number(written) and written<=n, "logged prefix")
    stop = next((i for i,r in enumerate(rows[:written]) if r["status"]=="unissued"), written)
    need(all(r["status"]=="unissued" for r in rows[stop:written]),"broken logged tail")
    if written<n:
        need(disposition=="recovered" and rows[written]["status"]=="interrupted"
             and all(r["status"]=="unissued" and r["reason"]=="recovered"
                     for r in rows[written+1:]), "broken recovery tail")
    if disposition == "complete":
        need(not unknown and not tail, "missing assignments")
    out = Counter(grade(r) for r in ok)
    matched = out["primary"] + out["secondary"]
    groups = {}
    for key in AUTHORITIES:
        cohort = [r for r,q in zip(rows,refs,strict=True) if q["authority"]==key]
        groups[key] = dict(assigned=len(cohort),attempted=sum(r["issued"] for r in cohort),
                           grades=Counter(map(grade,cohort)))
    eligible = sum(groups[a]["attempted"] for a in ("v3","hdt"))
    need(matched+out["mismatch"]<=eligible, "reference opportunities")
    segments = rec["segments"]
    need(rec["starts"] == len(segments) and all(type(s["ready"]) is bool and
         type(s["closed"]) is bool and (not s["ready"] or number(s["startup_ns"]))
         for s in segments), "worker count")
    for row in rows:
        if "start" in row:
            need(row["start"]<=len(segments) and (not row["issued"] or
                 segments[row["start"]-1]["ready"]), "unready worker")
        else:
            need(not row["issued"], "missing worker")
    counts = Counter(str(s["exit"]) for s in segments if s["closed"])
    need(all(s.get("guard") in GUARD|{None} and
             (s.get("exit") is None or type(s["exit"]) is int) for s in segments), "worker outcome")
    elapsed = rec.get("elapsed_ns")
    calls = dist(r["call_ns"] for r in rows if "call_ns" in r)
    if disposition=="recovered":
        need(elapsed is None,"clock on recovered sweep")
    else:
        need(number(elapsed) and elapsed>=calls["sum"] and elapsed>0
             and all(s["closed"] for s in segments),"elapsed or worker closure")
    full = disposition=="complete" and len(attempts)==n
    rates = dict(attempted=len(attempts),delivered=len(ok),primary=out["primary"],
                 secondary=out["secondary"],matched=matched)
    per_second = {k:round(v*1_000_000_000/elapsed,6) for k,v in rates.items()} if elapsed else None
    events = [dict(position=r["position"],status=r["status"],guard=r["guard"],
                   aborted=r["aborted"],poll=r["worker_exit"],
                   final=segments[r["start"]-1].get("exit") if r.get("start") else None)
              for r in rows if r["position"]==137 or r["guard"] or r["delivery_unknown"]]
    latency = {k:clocks([r for r in ok if grade(r)==k])
               for k in ("primary","secondary","mismatch","unverified")}
    by_status = {k:clocks([r for r in attempts if r["status"]==k]) for k in set(status)&ATTEMPT}
    return dict(api=mode,layout=layout,seal=pin(rec["seal"]),outcome=disposition,assigned=n,
                full_exposure=full,attempted=len(attempts),unissued_tail=tail,
                last_attempt=attempts[-1]['position'] if attempts else None,
                first_unissued=next((r["position"] for r in rows if r["status"]=="unissued"),None),
                logged_unissued=written-stop, written=written, unknown_delivery=unknown,
                startup_unissued=startup,delivered=len(ok),matched=matched,grades=out,
                status=status,authority=groups,eligible_attempts=eligible,
                aborts=Counter(r["status"] for r in attempts if r["aborted"]),
                events=events,tail_reasons=Counter(r["reason"] for r in rows if r["status"]=="unissued"),
                elapsed_ns=elapsed,observed_per_second=per_second,attempts=clocks(attempts),
                delivered_clocks=clocks(ok),status_clocks=by_status,grade_clocks=latency,
                calls_ns=calls,starts=len(segments),exits=counts,ready=sum(s["ready"] for s in segments),
                worker_guards=Counter(s["guard"] for s in segments if s.get("guard")),
                startup_ready_ns=dist(s["startup_ns"] for s in segments if s["ready"]))


def agreement(pool):
    return len({(r["answer"],r["rows"],r.get("blank_nodes",0)) for r in pool}) == 1


def compare(a,b,stats,runs,closed):
    joint, equal = [], []
    wins, unopposed = [0,0],[0,0]
    for pair in zip(runs[a],runs[b],strict=True):
        if all(r["issued"] for r in pair):
            joint.append(pair)
            if all(r["status"]=="ok" for r in pair) and agreement(pair):
                equal.append(pair)
            for i in (0,1):
                wins[i] += pair[i]["status"]=="ok" and pair[1-i]["status"]!="ok"
        else:
            for i in (0,1):
                unopposed[i] += pair[i]["status"]=="ok"
    both = sum(all(r["status"]=="ok" for r in p) for p in joint)
    for j,i in enumerate((a,b)):
        need(stats[i]["delivered"]==both+wins[j]+unopposed[j],"delivery decomposition")
    eligible = (closed and SCHEDULE[a][0]==SCHEDULE[b][0] and both==len(equal)
                and all(stats[i]["full_exposure"] and not stats[i]["grades"]["mismatch"]
                        for i in (a,b)))
    groups = {}
    for key in ("primary","secondary"):
        matched = [p for p in equal if all(grade(r)==key for r in p)]
        groups[key] = dict(n=len(matched))
        if eligible:
            groups[key]["clocks"] = [clocks([p[i] for p in matched]) for i in (0,1)]
    return dict(slots=[a,b],joint_attempts=len(joint),joint_deliveries=both,
                agreeing_deliveries=len(equal),conflicts=both-len(equal),common=groups,
                attempt_transitions=Counter(x["status"]+"->"+y["status"] for x,y in joint),
                one_sided_among_joint_attempts=wins,other_not_attempted=unopposed,
                descriptive_clocks_eligible=eligible)


def report(plan,refs,recs,runs,final=None,index=None):
    need(len(refs)==N and Counter(x["authority"] for x in refs)==AUTHORITIES
         and refs[136]["case"]=="multiple_bgps/224", "changed roster")
    need(len(recs)==len(runs)<=4 and (not final or len(recs)==4),"campaign length")
    records = [census(rows,rec,refs,i) for i,(rows,rec) in enumerate(zip(runs,recs,strict=True))]
    for pool in zip(*runs,strict=True):
        labels = {}
        for r in pool:
            if r["status"]=="ok":
                n = r["answer"]
                sig = (r["rows"],r.get("blank_nodes",0),grade(r))
                need(n<=len(labels) and labels.setdefault(n,sig)==sig,"answer label")
    # Match layouts as V5 -> SEG, then compare APIs within each layout.
    pairs = [compare(a,b,records,runs,final is not None) for a,b in ((0,1),(3,2),(0,3),(1,2))
             if max(a,b)<len(runs)]
    totals = {k:sum(s[k] for s in records) for k in
              ("assigned","attempted","delivered","matched","unissued_tail",
               "unknown_delivery","startup_unissued")}
    data = dict(format="original-exposure-v1",plan=pin(plan),final=final,index=index,
                scheduled=N*4,no_sealed_observation=(4-len(runs))*N,
                observed=totals,sweeps=records,pairs=pairs)
    if len(runs)==4:
        attempts = [p for p in zip(*runs,strict=True) if all(r["issued"] for r in p)]
        delivered = [p for p in attempts if all(r["status"]=="ok" for r in p)]
        agreed = [p for p in delivered if agreement(p)]
        data["four_way"] = dict(attempted=len(attempts), delivered=len(delivered),
                                agreeing=len(agreed), grades=Counter(grade(p[0]) for p in agreed))
    return data


def read(path,digest):
    need(path.is_file() and not path.is_symlink(), "regular file required")
    raw = path.read_bytes()
    need(sha256(raw).hexdigest()==pin(digest),"digest mismatch")
    return raw


def parse(raw):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj)==len(pairs),"duplicate key")
        return obj
    return json.loads(raw,object_pairs_hook=unique)


def design(doc):
    page = doc["pages"]
    jobs = [dict(index=i,layout=l,mode=m,page=page,key=f"{i:02}-{m}-{l}-{page}")
            for i,(m,l) in enumerate(SCHEDULE)]
    need(page in ("off","weighted-sparse") and doc["jobs"]==jobs and doc["owned"] is False
         and doc["workload"]==QUERIES and doc["eligibility"]==ELIGIBLE and doc["kit"]==KIT
         and doc["limits"]["max_rows"]==100000 and doc["limits"]["max_bytes"]==32<<20,
         "wrong collector, roster or caps")


def public(root,index):
    files = parse(read(root/"index.json",index))
    need(set(files)=={"summary.json","campaign.json.gz","observations.json.gz","eligibility.csv"}
         and files["eligibility.csv"]==ELIGIBLE,"release inventory")
    payload = {name:read(root/name,digest) for name,digest in files.items()}
    refs = list(csv.DictReader(payload["eligibility.csv"].decode().splitlines()))
    meta,runs = [parse(gzip.decompress(payload[k+".json.gz"])) for k in ("campaign","observations")]
    need(meta["format"]=="wd-full-public-697-v1","wrong release")
    design(meta["design"])
    doc = report(meta["plan"],refs,meta["sweeps"],runs,pin(meta["final"]),index)
    # Reconcile only shared quantities. The original all-slot one-sided
    # delivery counts include requests never attempted on the other side.
    for x,y in zip(parse(payload["summary.json"])["sweeps"],doc["sweeps"],strict=True):
        need((x["assigned"],x["issued"],x["completed"],x["status"],x["elapsed_ns"])==
             (N,y["attempted"],y["delivered"],y["status"],y["elapsed_ns"]),"marginal drift")
        need(x["request_wall_ns"]==y["attempts"]["wall_ns"] and
             x["completed_latency"]==y["delivered_clocks"] and
             all(x[k+"_latency"]==y["grade_clocks"][k] for k in ("primary","secondary")),
             "clock drift")
    return doc


if __name__ == "__main__":
    if len(sys.argv)!=3:
        raise SystemExit("coverage.py PUBLIC_DIRECTORY INDEX_SHA256")
    print(json.dumps(public(Path(sys.argv[1]),sys.argv[2]),sort_keys=True,indent=2))
