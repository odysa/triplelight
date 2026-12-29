"""Descriptive paired statistics. One worker owns two dependent timed calls."""
from collections import Counter
from decimal import Decimal, localcontext
from itertools import combinations
from math import prod

from checks import APIS, ARMS, BUDGETS, CASES, EXITS, HDT, OBS, PASSES, PHASES, REPORTS, TYPED, need, verify

CLOCKS = ("native_ns", "wall_ns")
FIELDS = ("ready_ns","peak_rss_kib","cgroup_peak_bytes","resident_pages",
          "user_us","system_us","minor_faults","major_faults","inblock","oublock")


def pct(values):
    xs = sorted(values)
    n = len(xs)
    need(n > 0, "empty distribution")
    return dict(n=n, minimum=xs[0], maximum=xs[-1], total=sum(xs),
                **{"p"+str(p):xs[(p*n+99)//100-1] for p in (50,95,99)})


def distribution(values):
    need(len(values)==18 and all(v>0 for v in values), "incomplete timing cell")
    return dict(**pct(values), serial_qps=round(len(values)*1e9/sum(values),9), blocks=values)


def ratio(values, reference):
    need(len(values)==len(reference)==18, "unpaired timing")
    with localcontext() as ctx:
        ctx.prec = 48
        r = Decimal(prod(values)) / Decimal(prod(reference))
        gm = float(round(r ** (Decimal(1)/len(values)), 9))
    pairs = list(zip(values,reference,strict=True))
    return dict(geometric_ratio=gm, slower=sum(x>y for x,y in pairs), faster=sum(x<y for x,y in pairs),
                ties=sum(x==y for x,y in pairs), slower_blocks=[k for k,(x,y) in enumerate(pairs,1) if x>y],
                block_ratios=[round(x/y,9) for x,y in pairs])


def timing(timed, high):
    cells, pairs = [], []
    for api in APIS:
        for sample in PASSES:
            eligible = {}
            for arm in ARMS:
                group = [c for c in timed if c["api"]==api and c["sample"]==sample and c["arm"]==arm]
                need([r["block"] for r in group]==list(range(1,19)), "missing timed block")
                statuses = Counter(row["status"] for row in group)
                ok = statuses["match"]==18
                verified = (api,arm) in high
                cell = dict(api=api, sample=sample, arm=arm, outcomes=dict(statuses), assigned=len(group),
                            correct=statuses["match"], verified_high=verified, ratio_eligible=ok and verified)
                if ok:
                    for clock in CLOCKS:
                        cell[clock] = distribution([c[clock] for c in group])
                    if verified:
                        eligible[arm] = cell
                cells.append(cell)
            for base, arm in combinations(eligible,2):
                for field in CLOCKS:
                    pairs.append(dict(api=api, sample=sample, arm=arm, denominator=base, field=field,
                                      **ratio(eligible[arm][field]["blocks"], eligible[base][field]["blocks"])))
    return cells, pairs


def summary(table):
    workers, probes = verify(table)
    calls = table["calls"]
    phases, memory = {}, []
    for phase in PHASES:
        source = [row for row in calls if row["phase"]==phase]
        observed = [row for row in workers if row["phase"]==phase]
        phases[phase] = dict(services=len(observed), calls=len(source),
            outcomes=dict(Counter(c["status"] for c in source)), acquisition_exit=0, audit_exit=EXITS[phase],
            worker_exit_counts=dict(Counter(str(w["exit_code"]) for w in observed)),
            trace=dict(Counter(p["decision"] for p in probes if p["phase"]==phase)))
        groups = {}
        for row in observed:
            dimensions = (row["api"], row["arm"], row["case"], row["budget_mib"])
            groups.setdefault(dimensions,[]).append(row)
        for (api,arm,case,budget), group in groups.items():
            memory.append(dict(phase=phase, api=api, arm=arm, case=case, budget_mib=budget, services=len(group),
                               **{k:pct([w[k] for w in group]) for k in FIELDS}))
    controls, diagnostic = [], []
    high = set()
    traced = {(p["phase"], p["unit"]):p for p in probes}
    for row in calls:
        if row["phase"]=="timed":
            continue
        entry = {k:row[k] for k in ("phase","unit","case","api","arm","budget_mib","status","rows")}
        if row["case"] != "target":
            controls.append(entry)
            continue
        trace = traced.get((row["phase"],row["unit"]))
        route = trace["decision"] if trace else "outside"
        entry["route"] = route
        entry["direct"] = route=="accepted" and row["status"]=="match"
        diagnostic.append(entry)
        if row["phase"]=="diagnostic" and row["budget_mib"]==1024 and row["status"]=="match" and (
           entry["direct"] or (row["arm"] in "SU" and route=="outside")):
            high.add((row["api"],row["arm"]))
    need(len(controls)==54 and all(x["status"]=="match" for x in controls), "controls")
    cells, pairs = timing([r for r in calls if r["phase"]=="timed"], high)
    need(len(cells)==36 and len(pairs)==168 and sum(x["ratio_eligible"] for x in cells)==28,
         "paired denominators")
    success = sum(c["status"]=="match" for c in calls)
    need(success==598 and len(calls)-success==196, "combined verdicts")
    return dict(phase_reports=REPORTS, acquisition_commitment=OBS, hdt_receipt=HDT, answer_commitment=TYPED,
                reference_rows=CASES, phases=phases, assignments=len(calls), matches=success, services=len(workers),
                cells=cells, pairs=pairs, memory=memory, physical=probes, controls=controls, target=diagnostic)


def tsv(header, rows):
    out = [header.replace(" ","\t")]
    for row in rows:
        need(len(row)==len(header.split()), "derived table width")
        out.append("\t".join("-" if x is None else str(x) for x in row))
    return ("\n".join(out)+"\n").encode("ascii")


def tables(s):
    latency = []
    for c in s["cells"]:
        for clock in CLOCKS:
            dist = c.get(clock,{})
            latency.append([c["api"],c["sample"],c["arm"],clock,c["assigned"],c["correct"],
                            c["outcomes"].get("memory_limit",0),
                            *[dist.get(k) for k in ("p50","p95","p99","total","serial_qps")]])
    pairs = [[r[k] for k in ("api","sample","field","arm","denominator","geometric_ratio","faster","ties","slower")]
             +r["block_ratios"] for r in s["pairs"]]
    raw = s["physical"]
    fields = list(raw[0])
    phys = [[r[k] for k in fields] for r in raw]
    return {
        "latency.tsv":tsv("api sample arm clock assigned correct memory_limit p50_ns p95_ns p99_ns total_ns serial_qps", latency),
        "pairs.tsv":tsv("api sample clock arm reference geometric_ratio faster ties slower "+" ".join("b"+str(i) for i in range(1,19)), pairs),
        "accounting.tsv":tsv(" ".join(fields),phys),
    }
