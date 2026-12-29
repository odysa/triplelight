"""Readable tables from the verified public ledger."""
from checks import ARMS, APIS, BUDGETS, LABELS, MIB, PASSES, PHASES, PROBES

API_LABEL = {"ids":"Embedded Rust","http":"HTTP"}


def md(lines, header, rows):
    lines.append("| "+" | ".join(header)+" |")
    lines.append("|---"+"|---:"*(len(header)-1)+"|")
    for row in rows:
        lines.append("| "+" | ".join(str(v) for v in row)+" |")
    lines.append("")


def show_ms(t):
    return f"{t/1e6:,.2f}"


def results(s):
    buf = ["# WDBench positive return under a fixed query allowance", "",
           "All 794 assignments remain visible, including 196 memory refusals. "
           "The 598 typed matches include pilot and diagnostic calls. Only the timed phase contributes latency samples.",
           "", "## Acquisition and verdicts", "",
           "Every acquisition exited 0. Audit exit 3 records a complete archive with adverse outcomes. "
           "Worker exit 0 indicates normal termination. Exit −15 records controlled server shutdown by SIGTERM. "
           "Neither provides credit for a failed answer.", ""]
    rows = []
    for phase in PHASES:
        c = s["phases"][phase]
        rows.append([phase,c["services"],c["calls"],c["outcomes"]["match"],c["outcomes"].get("memory_limit",0),
                     c["trace"].get("accepted",0), c["trace"].get("declined",0),
                     c["worker_exit_counts"].get("0",0), c["worker_exit_counts"].get("-15",0), c["audit_exit"]])
    md(buf,["Phase","Workers","Calls","Matches","Refused","Accepted traces","Declined","Exit 0","Exit −15","Audit exit"],rows)
    buf += ["## Memory feasibility", "",
            "The target has 235 rows. The three singleton controls have 30, 46 and 204. "
            "All 54 control probes at 1,024 MiB matched without a union trace. They provide correctness checks only. "
            "Both pilot probes used Span at 1,024 MiB and matched. Pilot probes stay outside the sweep.", "",
            "![Two API outcomes at each query allowance](budget.svg)", "",
            "Each cell gives direct matches over the five diagnostic budgets, in MiB. A dash means no match at a tested allowance. "
            "All other target probes hit the query memory limit. No timed or historical call contributes to these sets.", ""]
    rows = []
    for arm in ARMS:
        row = [arm+" "+LABELS[arm]]
        for api in APIS:
            values = [r["budget_mib"] for r in s["target"] if r["phase"]=="diagnostic" and r["api"]==api
                      and r["arm"]==arm and r["direct"]]
            row.append(", ".join(map(str,values)) or "—")
        rows.append(row)
    md(buf, ["Arm","Rust","HTTP"],rows)
    buf += ["## Diagnostic charges and seeks", "",
            "At 1,024 MiB both APIs reported the same counters for each active strategy. "
            "The table counts the shared candidate identifiers once, then adds the SCC workspace. "
            "Packed and Compact report requests. The other five report charges. These are component subtotals, "
            "excluding unrelated operators and the engine cache. Seeks count calls to the index, including calls served from memory.", ""]
    rows = []
    for arm in ARMS[2:]:
        a,b = [p for p in s["physical"] if p["phase"]=="diagnostic" and p["budget_mib"]==1024 and p["arm"]==arm]
        fields = ["id_bytes","scc_bytes","subtotal",*PROBES,"total_seeks"]
        if any(a[k]!=b[k] for k in fields):
            raise ValueError("different physical counters by API")
        rows.append([arm+" "+LABELS[arm]] + [f"{a[k]:,}" for k in fields])
    md(buf,["Arm","IDs B","SCC B","Subtotal B","Count","Fill","Edge","Order","All seeks"],rows)
    buf += ["[All traced charges and prefixes](accounting.tsv) · [Physical counters](data/traces.tsv)", "",
            "A refused initial count gives a prefix bound. An unpaid search has no charged subtotal. For Span, "
            "the component peak is the largest of column construction, retained IDs plus search, and retained IDs "
            "plus the surviving bitmap and output. Do not add the output to the search peak.", ""]
    buf += ["### Span across all five allowances", "",
            "Both APIs agreed on each row. Span retained 409,424 bytes of identifiers and reached 410,448 bytes during construction. "
            "At 1 MiB the column finished, but the search never opened. At 2 MiB the smaller stack admitted the traversal. "
            "At 4 MiB and above the strategy reserved a larger stack. A larger allowance can increase the component charge.", ""]
    rows = []
    for budget in BUDGETS:
        a,b = [p for p in s["physical"] if p["phase"]=="diagnostic" and p["budget_mib"]==budget and p["arm"]=="T"]
        if any(a[k]!=b[k] for k in ("id_bytes","scc_bytes","subtotal","component_peak","decision","total_seeks")):
            raise ValueError("Span disagreement")
        stack = a["scc_bytes"]-4*a["candidates"]-22816 if a["scc_bytes"] else 0
        rows.append([budget,a["decision"],f'{stack:,}',f'{a["scc_bytes"]:,}',f'{a["component_peak"]:,}',f'{a["total_seeks"]:,}'])
    md(buf,["MiB","Decision","Stack B","SCC B","Component peak B","Seeks"],rows)
    buf += ["## Timing at 1,024 MiB", "",
            "Times below are milliseconds on the API’s native clock. The nearest-rank median is the ninth sorted observation. "
            "The 95th and 99th percentiles both equal the maximum of 18 observations. "
            "Serial QPS divides 18 by total native seconds. No successful-answer latency or rate is defined for a refused arm. "
            "The [complete timing table](latency.tsv) includes client-wall summaries and all refusal counts.", ""]
    for api in APIS:
        buf += ["### "+API_LABEL[api], "", f"![{API_LABEL[api]} distribution by strategy]({api if api=='http' else 'rust'}.svg)", ""]
        rows=[]
        for arm in ARMS:
            rr = [arm+" "+LABELS[arm]]
            for part in PASSES:
                cell = next(c for c in s["cells"] if (c["api"],c["arm"],c["sample"])==(api,arm,part))
                rr.append(f'{cell["correct"]}/18')
                if "native_ns" not in cell:
                    rr.extend(["—"]*3)
                    continue
                dist = cell["native_ns"]
                rr.extend([show_ms(dist["p50"]),show_ms(dist["p95"]),f'{dist["serial_qps"]:.3f}'])
            rows.append(rr)
        md(buf,["Arm","First","p50","p95 = p99","QPS","Repeat","p50","p95 = p99","QPS"],rows)
    buf += ["## Paired observations", "",
            "Each entry gives the geometric mean of 18 within-block native latency ratios, then the number of blocks "
            "in which the numerator was slower. A ratio above one is a regression. The two passes reuse workers. "
            "Read columns separately. [All 168 comparisons](pairs.tsv) retain each block ratio for each API, pass and clock. "
            "The combinations share observations.", ""]
    rows=[]
    for i,ref in enumerate(ARMS[2:],2):
        for arm in ARMS[i+1:]:
            row = [arm+" / "+ref]
            for api in APIS:
                for sample in PASSES:
                    r = next(r for r in s["pairs"] if (r["arm"],r["denominator"],r["api"],r["sample"],r["field"])
                             ==(arm,ref,api,sample,"native_ns"))
                    row.append(f'{r["geometric_ratio"]:.4f} · {r["slower"]}')
            rows.append(row)
    md(buf,["Numerator / reference","Rust first","Rust repeat","HTTP first","HTTP repeat"],rows)
    buf += ["## Timed worker memory", "",
            "MiB for 18 workers per arm and API. Each worker peak spans startup, first and repeat. "
            "Process RSS includes the executable, engine, mapped pages and other state. The cgroup also accounts for "
            "the collector and charged file cache. Neither measure isolates query scratch. S and U include only failed calls.", ""]
    rows=[]
    for arm in ARMS:
        rr=[arm+" "+LABELS[arm]]
        for api in APIS:
            item=next(r for r in s["memory"] if (r["phase"],r["arm"],r["api"])==("timed",arm,api))
            for key,scale in (("peak_rss_kib",1024),("cgroup_peak_bytes",MIB)):
                stat=item[key]
                rr.append(f'{stat["p50"]/scale:,.2f} / {stat["maximum"]/scale:,.2f}')
        rows.append(rr)
    md(buf,["Arm · p50 / max","Rust RSS","Rust group","HTTP RSS","HTTP group"],rows)
    buf += ["The [worker ledger](data/workers.tsv) retains all 470 assignments across phases, including launch readiness, "
            "post-run resident pages, process CPU time, page faults and block I/O counters. "
            "Join it to the [call ledger](data/calls.tsv) by phase and unit. A repeated unit belongs to one worker.", ""]
    return ("\n".join(buf)).encode("utf-8")
