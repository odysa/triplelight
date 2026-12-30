"""Rejoin every cross-over call to the immutable strict ARQ result and rank receipts."""
from collections import Counter
import argparse
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
PRIOR = ROOT / "prior"
sys.path.insert(0, str(PRIOR))
sys.path.insert(0, str(ROOT))
import captured
import ledger
import verify
from proof import PAGES, VARS, compact, digest, need, prepare, unique

OLD = "8dd3892b3cd6a27b45195559cac9314edcad0308754fc5adf13e39f1df7ca1f6"
BATCH = "5d03f6f6c8fb4a897912cc6b309e0eb26bdf7608edd700012a899e3d1d303fdf"
INVENTORY = "d6c806bbf8a7e37218270b827522335ae7946f16811a65bcb9fc1258a04496fd"
STOCK = "7f6a8e2306d05afa2edfd293482c50418eaccfa368f9e011ba8e36da5839ab89"
PROGRAMS = "00421b286fbccd6a47b99ac109ddde478816be6ff81090215d5f645cd7ef9ecd"
KIT = "7d89aea83f42d356723ab1ae532416189e0db025016902d29e23b12761f0e096"
OBSERVATIONS = "996315814d9d7270282298a4b6ff6941461cd41c2d531aecc2908f36ca41e8d8"
PLAN = "a507a2d4c1d87f94158f0c25cc2a5505f5b4c61820f05190fc7b4e8cc1e5a3ff"
FINAL = "8bbe1aee734cbbb2222b3a1cbd6af751d59367a9dae75ffe65bb1991a3ce30fe"
ARMS = "off inc_off rank inc_rank profile inc_profile suffix inc_suffix inc_weighted inc_sparse".split()
APIS = ("ids", "owned", "http")
LIMITS = dict(cache_mb=1024, memory_mb=1024, timeout=30, grace=4, startup_timeout=140,
              threads=1, scratch_mb=256, file_mb=64, min_free_mb=4096)
ERRORS = {"memory_limit", "unissued", "client_timeout", "timeout", "transport_error", "exception",
          "unsupported", "storage_error", "error", "other_failure"}
ROLES = {(0,): "L", (1,): "R", (0,1): "E"}


def parse(data):
    return json.loads(data, object_pairs_hook=unique)


def sha(path):
    return digest(path.read_bytes())


def describe(obj):
    return json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+"\n"


def schedule(pages):
    cases = [{k:p[k] for k in ("id","offset","limit")} for p in pages]
    cells = [(i,a) for i in range(len(cases)) for a in APIS]
    cells.sort(key=lambda item: digest(f"incidence-10:{item[0]}:{item[1]}".encode()))
    first = []
    for i,(case,api) in enumerate(cells):
        first.append([(case, api, ARMS[(i+j)%10]) for j in [0,1,9,2,8,3,7,4,6,5]])
    diagnostic = [t for group in first for t in group[3:]+group[:3]]
    timed = [t for group in first for t in group]
    prior = {t:i for i,t in enumerate(diagnostic)}
    slots, jobs = [], []
    for block,order in enumerate([diagnostic,timed,timed[::-1]]):
        for key in order:
            case,api,arm = key
            slot = dict(case=case, api=api, arm=arm, block=block, warmup=0,
                        phase="timed" if block else "diag", calls=4 if block else 1,
                        cache="cold" if block else "natural")
            jobs.append(dict(slot, slot=len(slots), diagnostic=prior[key], sent=digest(ledger.query(cases[case]))))
            slots.append(slot)
    need(digest(compact(dict(cases=cases, slots=slots, limits=LIMITS)))==BATCH,"registered design")
    need(len(jobs)==1170 and len(prior)==390, "schedule coverage")
    return jobs


def reference():
    need(sha(PRIOR/"SHA256SUMS")==OLD, "original seal")
    verify.verify_seal()
    pages, files, result = prepare()
    need(result == (PRIOR/"jena.tsv").read_bytes(), "strict Jena trace")
    matrix, registered = [], []
    for i,case in enumerate(pages):
        choices = []
        for side,p in enumerate(case["pages"]):
            rows = p["rows"]
            identity = ledger.direction(rows)
            need(identity["body"]==digest(files[f"{i}-{side}.srj"]), "SRJ body")
            choices.append(identity)
        refs = [{k:d[k] for k in ("rows","order","bag")} for d in choices]
        registered.append({k:case[k] for k in ("id","limit","offset")} | {"orientations":refs})
        matrix.append(choices)
    return matrix, registered, schedule(pages)


def match(choices, call):
    """Require the exact typed response, projected order, bag, and all orientations."""
    need(call["status"]=="ok" and call["valid"] is True and call["reason"]=="ok", "valid result")
    need(call["columns"]==VARS, "projection")
    roles = tuple(i for i,d in enumerate(choices) if call["body"]==d["body"])
    bags = [i for i,d in enumerate(choices) if call["bag"]==d["bag"]]
    need(roles and compact(call["roles"])==compact(roles) and compact(call["bag_roles"])==compact(bags),
         "physical and bag orientations")
    want = choices[roles[0]]
    need(compact({k:call[k] for k in want})==compact(want), "different term commitment")
    need((len(roles)==2)==(want["rows"]==0), "ambiguous nonempty page")
    return ROLES[roles]


def commitment(index, code, fact):
    return "\t".join(map(str,[index,code,fact["rows"],fact["bytes"],fact["body"],fact["order"],fact["bag"]]))


def key(job):
    return (job["slot"], job["api"], job["arm"], job["block"], job["case"])


def extract(packet, ref):
    matrix, registered, jobs = ref
    need(packet["format"]=="wdbench-inc-sparse-public-v1" and packet["trusted"] is True, "untrusted archive")
    need(compact(packet["cases"])==compact(registered), "registered answers")
    need(digest(compact(packet["inventory"]))==INVENTORY and digest(compact(packet["builds"]))==PROGRAMS,
         "different graph or executable")
    limits = dict(LIMITS, max_rows=128,max_bytes=65536,expected_triples=1253567798)
    need(compact(packet["limits"])==compact(limits),"different limits")
    r = packet["receipts"]
    need((r["batch_sha"],r["pages_sha"],r["kit_sha"])==(BATCH,PAGES,KIT),"incorrect sources")
    signatures, assignments = {}, []
    for job, worker in zip(jobs,packet["workers"],strict=True):
        need(compact(job)==compact(worker["job"]), "assignment drift")
        need(type(worker["ok"]) is bool and len(worker["details"])==job["calls"],"call coverage")
        blocked = job["block"]>0 and not packet["workers"][job["diagnostic"]]["ok"]
        need((worker["reason"]=="blocked")==blocked and (worker["reason"]=="ok")==worker["ok"],
             "diagnostic status")
        statuses = []
        i = job["case"]
        for index,d in enumerate(worker["details"]):
            need(d["index"]==index and d["warmup"] is False, "call index")
            if d["status"]=="ok":
                code = match(matrix[i],d)
                if job["block"]:
                    need(all(d[k] is True for k in ("same_order","same_bag","same_body")),"diagnostic comparison")
                item = commitment(i,code,d)
                need(signatures.setdefault((i,code),item)==item, "inconsistent body")
            else:
                code = d["status"]
                need(code in ERRORS and d["valid"] is False and d["reason"]!="ok","unexplained failure")
            statuses.append(code)
        row = (*key(job), int(worker["ok"]), ",".join(statuses))
        assignments.append("\t".join(map(str,row)))
    return "\n".join(assignments)+"\n", "".join(signatures[k]+"\n" for k in sorted(signatures))


def replay(ref, assignments, commitments):
    matrix, registered, jobs = ref
    claims = {}
    for row in commitments.splitlines():
        i,code,_ = row.split("\t",2)
        i = int(i)
        need(0<=i<len(matrix) and (i,code) not in claims,"duplicate or invalid signature")
        roles = tuple(j for j,d in enumerate(matrix[i]) if row==commitment(i,code,d))
        need(roles and ROLES[roles]==code,"incorrect response")
        claims[i,code] = matrix[i][roles[0]]
    seen, diag = set(), {}
    totals = Counter()
    counts = {k:Counter() for k in ("ids","owned","http","V5","SEG","diag","timed",*ARMS)}
    cases = [Counter() for _ in registered]
    statuses = Counter()
    eligible, equal = Counter(), Counter()
    for job,line in zip(jobs,assignments.splitlines(),strict=True):
        *values,success,symbols = line.split("\t")
        need(values==list(map(str,key(job))) and success in ("0","1"),"unexpected job")
        i,arm,api = job["case"],job["arm"],job["api"]
        layout = "SEG" if arm.startswith("inc_") else "V5"
        slots = symbols.split(",")
        need(len(slots)==job["calls"],"call count")
        if not job["block"]:
            diag[job["slot"]] = (success, slots[0])
        passed, initial = diag[job["diagnostic"]]
        blocked = job["block"]>0 and passed=="0"
        need(not blocked or set(slots)=={"unissued"},"failed diagnostic escaped quarantine")
        cell = Counter(workers=1, passed_workers=int(success), blocked_workers=int(blocked))
        for code in slots:
            cell["calls"]+=1
            if code in ERRORS:
                need(success=="0", "failed call in successful worker")
                statuses[code]+=1
                cell[code]+=1
                continue
            need(code==initial and (i,code) in claims,"changed role or missing signature")
            statuses["ok"]+=1
            seen.add((i,code))
            cell["ok"]+=1
            cell["rows"]+=claims[i,code]["rows"]
            cell["empty" if code=="E" else "first_"+code]+=1
        if job["block"] and success=="1":
            # One worker per arm, all with the same cache, calls and warmup.
            # A role identifies the exact columns, order, bag and serialized body.
            group_key = (i,api,job["block"])
            eligible[group_key] += 1
            equal[group_key,initial] += 1
        for group in (totals,cases[i],counts[api],counts[arm],counts[layout],counts[job["phase"]]):
            group.update(cell)
    need(seen==set(claims) and totals["calls"]==sum(job["calls"] for job in jobs), "coverage")
    details = [dict(calls, query=case["id"], offset=case["offset"], limit=case["limit"])
               for calls,case in zip(cases,registered,strict=True)]
    pairs = dict(eligible=sum(n*(n-1)//2 for n in eligible.values()),
                 equal=sum(n*(n-1)//2 for n in equal.values()))
    return dict(all_calls=totals, statuses=statuses, breakdown=counts, by_case=details, timed_worker_pairs=pairs,
                unique_body_digests=len({d["body"] for d in claims.values()}),
                matched_cases=len({i for i,_ in seen}))


def read_archive(path, ref):
    data = path.read_bytes()
    need(digest(data)==OBSERVATIONS,"wrong public ledger")
    packet = parse(gzip.decompress(data))
    assignments, claims = extract(packet,ref)
    result = replay(ref,assignments,claims)
    header = {k:packet[k] for k in ("receipts","inventory","builds")}
    header["ledger"] = digest(data)
    return packet, header, assignments, claims, result


def receipt(meta, summary):
    ids = meta["receipts"]
    need((meta["ledger"],ids["plan_sha"],ids["final_sha"])==(OBSERVATIONS,PLAN,FINAL),"capture pins")
    need(ids["inventory_sha"]==STOCK, "inventory receipt")
    need(ids["batch_sha"]==BATCH and ids["pages_sha"]==PAGES and ids["kit_sha"]==KIT,
         "unregistered receipt")
    need(digest(compact(meta["inventory"]))==INVENTORY and digest(compact(meta["builds"]))==PROGRAMS,
         "inventory or worker drift")
    store = meta["inventory"]
    v5 = store["v5"]["sha256"]
    need(v5["dictionary.unified"]==store["seg"]["sha256"]["dictionary.unified"], "dictionary ID drift")
    need(digest(compact(v5).rstrip(b"\n"))=="aec67e240497d344d18bc3980f7619045c32ccf3fd097860001db11400defdd8",
         "wrong V5 graph")
    qa = meta["qa"]
    all_calls = summary["all_calls"]
    need(qa["trusted"] is True and qa["plan_sha"]==ids["plan_sha"] and qa["final_sha"]==ids["final_sha"],
         "acquisition identities")
    need(qa["timed"]==summary["breakdown"]["timed"]["passed_workers"] and
         qa["paired"]==summary["timed_worker_pairs"]["equal"] and
         qa["complete"] is (qa["assigned"]==qa["passed"]), "worker pair accounting")
    need(qa["assigned"]==all_calls["workers"] and qa["calls"]==all_calls["calls"] and
         qa["valid"]==all_calls["ok"] and qa["passed"]==all_calls["passed_workers"] and
         qa["statuses"]==dict(summary["statuses"]) and qa["blocked"]==all_calls["blocked_workers"],
         "acquisition totals")


def resident(base,ref):
    """Optional archival comparison against the original captured call log and closure."""
    def checked_manifest(folder):
        manifest = base/folder/"SHA256SUMS"
        checked = {}
        for line in manifest.read_text().splitlines():
            pin,name = line.split("  ")
            need(Path(name).name==name and name not in checked, "source member")
            path = base/folder/name
            need(not path.is_symlink() and sha(path)==pin,"source manifest digest")
            checked[name] = pin
        return sha(manifest), checked

    root = base/"round"
    packet, header, assignments, claims, result = read_archive(base/"public/observations.json.gz",ref)
    public, members = checked_manifest("public")
    need(members["observations.json.gz"]==header["ledger"], "ledger sidecar")
    report, members = checked_manifest("report")
    plan = parse((root/"plan.json").read_bytes())
    final = parse((root/"final.json").read_bytes())
    qa = parse((base/"report/qa.json").read_bytes())
    pins = packet["receipts"]
    for name in ("pages","batch","plan","final"):
        need(sha(root/(name+".json"))==pins[name+"_sha"],name)
    builds = {k:{a:p[a]["sha"] for a in APIS} for k,p in plan["builds"].items()}
    need(plan["jobs"]==ref[2] and plan["inventory"]==packet["inventory"] and
         plan["limits"]==packet["limits"] and builds==packet["builds"] and plan["kit"]==KIT and
         plan["pages"]==PAGES and plan["batch"]==BATCH and plan["boot"]==final["boot"],"frozen plan")
    need(not final["drift"] and final["plan"]==pins["plan_sha"] and
         final["slots"]==len(ref[2]) and final["successful"]==qa["passed"],"capture closure")
    with (base/"report/calls.jsonl").open("rb") as stream:
        compare_calls(packet, stream)
    record = dict(header, public_manifest=public, report_manifest=report,
                  calls_jsonl=members["calls.jsonl"], qa=qa)
    receipt(record,result)
    return record, assignments, claims, result, captured.collect(base,packet)


def compare_calls(packet, stream):
    job_fields = "slot api arm block phase case cache".split()
    call_fields = "index status valid warmup body bytes columns rows order bag roles bag_roles same_order same_body same_bag".split()
    for worker in packet["workers"]:
        for detail in worker["details"]:
            row = parse(next(stream,b""))
            for key in job_fields:
                need(row[key]==worker["job"][key], "source job "+key)
            for key in call_fields:
                need(compact(row.get(key))==compact(detail.get(key)), "source call "+key)
    need(next(stream,None) is None,"trailing call report")


def earlier(bases, seen):
    history = parse((PRIOR/"audit.json").read_bytes())
    for base,panel in zip(bases,("mix","dual"),strict=True):
        data = (base/"public/observations.json.gz").read_bytes()
        ledger.compare(data,ledger.ARCHIVES[panel])
        packet = parse(gzip.decompress(data))
        calls = base/"report/calls.jsonl"
        need(sha(calls)==history[panel]["calls_jsonl"],"historical source")
        with calls.open("rb") as stream:
            compare_calls(packet,stream)
        pool = captured.collect(base,packet)
        for line in pool.splitlines():
            pin,encoded = line.split("\t")
            need(pin in seen and seen[pin]==captured.payload(pin,encoded),"historical body")


def tests(ref, assignments, claims):
    decisions, _, jobs = ref
    choices = decisions[0]
    rows = prepare()[0][0]["pages"][0]["rows"]
    raw = ledger.expected_body(rows)
    call = dict(choices[0], columns=VARS, status="ok", reason="ok", valid=True, roles=[0],bag_roles=[0])
    need(match(choices,call)=="L","positive control")
    # Keep the valid lexical bag and order signatures. Changing only the
    # serialized RDF kind, datatype or projection must still fail.
    for data in (
        raw.replace(b'"uri"', b'"literal"', 1),
        raw.replace(b'"uri"', b'"uri","datatype":"http://www.w3.org/2001/XMLSchema#anyURI"', 1),
        raw.replace(b'"uri"', b'"URI"', 1),
        raw.replace(b'"x1","x2"', b'"x2","x1"',1),
    ):
        verify.rejects(match,choices,dict(call,body=digest(data),bytes=len(data)))
    for change in (dict(rows=0),dict(roles=[1]),dict(order="0"*64),dict(bag="1"*64),
                   dict(columns=VARS[::-1]),dict(valid=False)):
        verify.rejects(match,choices,dict(call,**change))
    lines = assignments.splitlines()
    verify.rejects(replay,ref,"\n".join(lines[:-1]),claims)
    verify.rejects(replay,ref,"\n".join([lines[0],*lines[:-1]]),claims)
    verify.rejects(replay,ref,assignments,claims+claims)
    verify.rejects(replay,ref,assignments,claims.split("\n",1)[1])
    changed = lines.copy()
    index = next(i for i,line in enumerate(lines) if jobs[i]["block"] and line.endswith((",R",",L")))
    changed[index] = changed[index][:-1]+("L" if changed[index][-1]=="R" else "R")
    verify.rejects(replay,ref,"\n".join(changed),claims)
    return 15


def check_manifest():
    listed = set()
    expected = set("cross.py captured.py frames.tsv README.md verify.sh assignments.tsv commitments.tsv receipt.json summary.json".split())
    expected.add("prior/SHA256SUMS")
    for line in (PRIOR/"SHA256SUMS").read_text().splitlines():
        expected.add("prior/"+line.split("  ")[1])
    for line in (ROOT/"SHA256SUMS").read_text().splitlines():
        pin,name = line.split("  ")
        path = ROOT/name
        need(name in expected and name not in listed and path.resolve()==path and sha(path)==pin,name)
        listed.add(name)
    need(listed==expected,"incomplete kit manifest")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    external = parser.add_mutually_exclusive_group()
    external.add_argument("--archive",type=Path,help="original observations.json.gz")
    external.add_argument("--resident",type=Path,help="optional full captured experiment directory")
    parser.add_argument("--earlier",type=Path,nargs=2,metavar=("MIX","DUAL"),
                        help="optional original closed directories for the two previous acquisitions")
    args = parser.parse_args()
    check_manifest()
    ref = reference()
    verify.main()
    header = parse((ROOT/"receipt.json").read_bytes())
    assignments = (ROOT/"assignments.tsv").read_text()
    claims = (ROOT/"commitments.tsv").read_text()
    result = replay(ref,assignments,claims)
    frames = (ROOT/"frames.tsv").read_text()
    seen = captured.check(frames,claims)
    old = {r.split("\t")[1] for r in (PRIOR/"bodies.tsv").read_text().splitlines()}
    need(old==seen.keys(),"historical answer coverage")
    receipt(header,result)
    need(describe(result)==(ROOT/"summary.json").read_text(),"summary mismatch")
    if args.archive:
        need(sha(args.archive)==header["ledger"], "ledger changed")
        _,meta,records,bodies,summary = read_archive(args.archive,ref)
        need(all(header[k]==v for k,v in meta.items()),"archive receipts")
        need((records,bodies,summary)==(assignments,claims,result),"archive disagreement")
    elif args.resident:
        need(resident(args.resident,ref)==(header,assignments,claims,result,frames),"captured disagreement")
    if args.earlier:
        earlier(args.earlier,seen)
    n = tests(ref,assignments,claims)+captured.tests(frames,claims,verify.rejects)
    print("Ten-arm cross-over", dict(result["statuses"]), f"{n} rejected mutations")


if __name__=="__main__":
    main()
