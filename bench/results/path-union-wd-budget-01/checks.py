"""Independent reconstruction of the public block design, service accounting and admission gates."""
from collections import Counter
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PHASES = ("pilot", "diagnostic", "timed")
APIS = ("ids", "http")
ARMS = "SUPCBALIT"
LABELS = dict(S="Stock", U="Unset", P="Packed", C="Compact", B="Single", A="Adaptive",
              L="Plain", I="Bits", T="Span")
PASSES = ("first", "repeat")
CASES = dict(target=235, c1=30, c2=46, c3=204)
BUDGETS = (1, 2, 4, 8, 1024)
EXITS = dict(pilot=0, diagnostic=3, timed=3)
SIZES = dict(pilot=(2, 2, 2), diagnostic=(144, 144, 92), timed=(324, 648, 504))
REPORTS = dict(pilot="d8cf1e45d1294f28694766a2f00f94d176b38c6d6a650cc87cbec4ded115821c",
               diagnostic="d167e95fa20637fb33209882626e644db9d6eb641635d925654cc0890e6d7416",
               timed="dc33f4dfa84e1ebdcc77e46b862662175fdb1e4fcbb83b56cbe48cfbf7ea828d")
OBS = "939d1788004c8766bb9de1af45b29c48cb5f7f6b643806901b89a5f92ae4bbf1"
HDT = "f9b1aadae8e020b7ed4e84a719fa07c108f95fac8abf6c0837c1f9d3827eb6a5"
TYPED = "c95a96c24b6ee223150a4f3d470f8831ec687da88d2ac85973ae7aa29eae36e3"
HEADERS = dict(
    calls="phase unit block case api arm sample budget_mib status rows bytes failure_http native_ns wall_ns",
    workers="phase unit ready_ns resident_pages exit_code peak_rss_kib cgroup_peak_bytes user_us system_us major_faults minor_faults inblock oublock",
    traces=("phase unit mode decision arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows "
            "id_capacity rank_bytes stack_capacity id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes "
            "component_peak_bytes domain_complete"),
)
WORD = set("phase case api arm sample status mode decision".split())
PROBES = ("count_seeks", "fill_seeks", "edge_seeks", "order_seeks")
N = 179616
MIB = 1 << 20


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def decode(name, payload):
    lines = payload.decode("ascii").split("\n")
    need(lines[-1] == "" and lines[0] == HEADERS[name].replace(" ", "\t"), "schema")
    keys = HEADERS[name].split()
    for row in lines[1:-1]:
        values = {}
        for k, v in zip(keys, row.split("\t"), strict=True):
            if k in WORD:
                need(re.fullmatch(r"[A-Za-z0-9_]+", v), "text token")
                values[k] = v
            elif v == "-":
                values[k] = None
            else:
                n = int(v)
                need(str(n) == v and (-15 if k == "exit_code" else 0) <= n < 2**64, "integer")
                values[k] = n
        yield values


def read():
    folder = HERE / "data"
    table = {key:list(decode(key, (folder / (key+".tsv")).read_bytes())) for key in HEADERS}
    raw = (folder/"reports.json").read_bytes()
    reports = json.loads(raw)
    need((json.dumps(reports, sort_keys=True, indent=2)+"\n").encode("ascii") == raw, "report encoding")
    table["reports"] = reports
    return table


def order():
    """Generate the alternating Williams order via letter substitution and mirroring."""
    rows = []
    for k in range(9):
        tr = str.maketrans(ARMS, ARMS[k:]+ARMS[:k])
        word = "SUTPICLBA".translate(tr)
        rows.extend((word, word[::-1]))
    for col in zip(*rows, strict=True):
        need(Counter(col) == Counter(ARMS*2), "position imbalance")
    need(Counter(pair for row in rows for pair in zip(row,row[1:])) ==
         Counter({edge:2 for edge in permutations(ARMS,2)}), "adjacency imbalance")
    return rows


def schedule():
    rows = order()
    experiments = dict(
        pilot=[("target", 1024, "T")],
        diagnostic=[(case, budget, rows[2*i]) for i, (case,budget) in enumerate(
            [("target",b) for b in BUDGETS]+[(key,1024) for key in CASES if key != "target"])],
        timed=[("target",1024,row) for row in rows])
    for phase in PHASES:
        seq = 0
        for i, (case,budget,row) in enumerate(experiments[phase]):
            for api in (APIS[::-1] if i%2 else APIS):
                for arm in (row if api=="ids" else row[::-1]):
                    seq += 1
                    yield dict(phase=phase, unit=seq, block=i+1 if phase=="timed" else 0, case=case,
                               api=api, arm=arm, budget_mib=budget)


def service_key(row):
    return row["phase"], row["unit"]


def hierarchy(n):
    words = 0
    while n > 1:
        n = (n + 63) // 64
        words += n
    return words * 8


def physical(job, trace):
    """Validate charges without treating a denied request as allocated memory."""
    arm, limit = job["arm"], job["budget_mib"] * MIB
    need(trace["mode"] == LABELS[arm].lower() and trace["arms"] == 2, "wrong strategy")
    need(trace["decision"] in ("accepted","declined"), "unknown decision")
    accepted = trace["decision"] == "accepted"
    need(trace["rows"] == (235 if accepted else 0), "trace answer size")
    extra = HEADERS["traces"].split()[12:]
    fields = set()
    if arm in "BA":
        fields = {"id_capacity","rank_bytes","stack_capacity","domain_complete"}
    elif arm in "LI":
        fields = {"id_capacity","fresh_bytes","stack_bytes","domain_complete"}
    elif arm == "T":
        fields = set(extra[3:])
    need({k for k in extra if trace[k] is not None} == fields, "mode-specific counters")
    n, search = trace["candidates"], trace["scc_bytes"]
    count, fill, edges, reorder = (trace[k] for k in PROBES)
    complete = arm in "PC" or trace["domain_complete"] == 1
    need(0 < n <= N and (not complete or n==N) and (not accepted or complete), "domain")
    need(0 <= reorder <= 235 and (not reorder or edges) and (count or fill), "probe activity")
    need(not accepted or (fill and edges and reorder and search), "incomplete successful traversal")
    need(not edges or search, "unpaid traversal")
    peak = None
    if arm in "PC":
        ids = 8*n
        need(count and fill in (0,count) and search == n*(28 if arm=="P" else 20), "two-pass request")
        need(not fill or ids+search <= limit, "two-pass limit")
        need(not edges or fill, "missing fill")
    else:
        need(trace["domain_complete"] in (0,1) and (complete or not search), "partial search")
        cap = {"B":limit//36, "A":max(min(limit//14,65535), limit//20),
               "L":limit//12, "I":limit//12, "T":limit//4}[arm]
        need(n <= cap + int(not complete), "prefix exceeds ceiling")
        if arm == "T":
            ids, growth = trace["id_bytes"], trace["id_peak_bytes"]
            h, out = trace["fresh_bytes"], trace["output_bytes"]
            peak = trace["component_peak_bytes"]
            blocks = (n+128)//129
            directory = 40 * (1 << (blocks-1).bit_length())
            need(not count and complete and directory <= ids <= directory+8*(n-blocks), "encoded column")
            need(ids%8 == growth%8 == 0 and max(ids,directory*3//2) <= growth <= ids+max(1536,directory//2+1024),
                 "growth overlap")
            need(peak == max(growth, ids+search, ids+h+out) <= limit, "span high water")
            need(out == (32*235 if accepted else 0), "output charge")
        else:
            slots = trace["id_capacity"]
            ids = 8 * slots
            need(slots <= n * (1+int(complete)) and (not search or slots>=n), "raw allocation")
            if not complete:
                need((count and not fill) or (not count and n==slots+1), "partial collection")
            if count and search:
                need(count==fill and slots==n, "refill")
        need(ids+search <= limit, "workspace budget")
        if arm in "BA":
            rank, stack = trace["rank_bytes"], trace["stack_capacity"]
            need(not count and rank==(4 if search else 0) and stack<=n and bool(stack)==bool(search)
                 and search==rank*(3*n+4*stack) and (not search or (slots==n and (arm=="A" or stack==n))),
                 "rank charge")
        else:
            fresh, stack = trace["fresh_bytes"], trace["stack_bytes"]
            need(fresh==(hierarchy(n) if search and arm!="L" else 0), "bitmap")
            need(stack%4==0 and 0<=stack<=16*n and (stack >= 16 if search else stack == 0)
                 and search==(4*n+fresh+stack if search else 0), "membership charge")
    return dict(domain="full" if complete else "prefix", candidates=n, decision=trace["decision"],
                basis="request" if arm in "PC" else "charge", id_bytes=ids, scc_bytes=search,
                subtotal=ids+search if search else None, component_peak=peak,
                **{k:trace[k] for k in PROBES}, total_seeks=sum(trace[k] for k in PROBES))


def verify(table):
    reports = table["reports"]
    need(set(reports)==set(PHASES), "phase inventory")
    need(len({r["pin"] for r in reports.values()})==1, "registration drift")
    for phase, report in reports.items():
        encoded = (json.dumps(report, sort_keys=True, separators=(",",":"))+"\n").encode("ascii")
        need(sha256(encoded).hexdigest()==REPORTS[phase] and report["complete"] is True
             and not report["issues"] and not report["comparison_errors"], "unrecognized report")
    need(reports["timed"]["diagnostic_receipt"]==reports["diagnostic"]["receipt"], "unbound diagnosis")
    jobs = list(schedule())
    sequence, expected, events = [], [], []
    for j in jobs:
        sequence.append(service_key(j))
        for sample in PASSES if j["phase"]=="timed" else ("trace",):
            expected.append(dict(j, sample=sample))
        if j["phase"]!="timed" and j["arm"] not in "SU" and j["case"]=="target":
            events.append(j)
    workers, calls, traces = (table[name] for name in ("workers","calls","traces"))
    need(list(map(service_key,workers)) == sequence, "worker schedule")
    need(list(map(service_key,traces)) == list(map(service_key,events)), "activation coverage")
    by_worker = {}
    for row, job in zip(workers,jobs,strict=True):
        need(row["exit_code"] in ((0,) if job["api"]=="ids" else (-15,0)), "abnormal exit")
        need(0 < row["ready_ns"] <= 300_000_000_000 and row["resident_pages"] > 0
             and 0 < row["cgroup_peak_bytes"] <= 12*1024*MIB and row["peak_rss_kib"]>0, "memory or startup")
        need(all(type(v) is int for key,v in row.items() if key!="phase"), "worker counter")
        by_worker[service_key(job)] = dict(job, **{k:v for k,v in row.items() if k not in job})
    by_call = {}
    for row, wanted in zip(calls, expected, strict=True):
        need(all(row[k]==v for k,v in wanted.items()), "slot assignment")
        need(0 < row["native_ns"] <= row["wall_ns"], "clocks")
        if row["status"]=="match":
            need(row["rows"]==CASES[row["case"]] and 0<row["bytes"]<=32*MIB and row["failure_http"] is None,
                 "response metadata")
        else:
            need(row["status"]=="memory_limit" and row["rows"] is row["bytes"] is None
                 and row["failure_http"]==(503 if row["api"]=="http" else None), "refusal")
        by_call[(*service_key(row), row["sample"])] = row
    physical_rows = []
    reference = {}
    for event, job in zip(traces, events, strict=True):
        facts = physical(job,event)
        row = by_call[(*service_key(job),"trace")]
        need((facts["decision"]=="accepted") == (row["status"]=="match"), "acceptance and answer disagreement")
        if facts["decision"]=="accepted":
            category = "ordinary" if job["arm"] in "CL" else "pruned"
            for field in ("fill_seeks","edge_seeks","order_seeks"):
                key = (job["api"],field,category if field=="edge_seeks" else "all")
                need(reference.setdefault(key,facts[field])==facts[field], "accepted counter disagreement")
        physical_rows.append(dict(job, **facts))
    for phase, report in reports.items():
        counts = Counter(r["status"] for r in calls if r["phase"]==phase)
        states = Counter(e["decision"] for e in traces if e["phase"]==phase)
        services = sum(w["phase"]==phase for w in workers)
        need(counts==report["outcomes"] and states==report["target_trace"] and services==report["services"]
             and (services,sum(counts.values()),counts["match"])==SIZES[phase], "census")
    for c in calls:
        if c["case"]!="target":
            need(c["status"]=="match", "control")
        elif c["phase"]=="timed":
            need((c["arm"] in "SU") == (c["status"]=="memory_limit"), "timed success set")
    return list(by_worker.values()), physical_rows
