"""Replay an exact four-observation WDBench frequency table."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PHASES = ("gate", "diagnostic", "full")
APIS = ("ids", "http")
ARMS = ("N", "V")
SWEEPS = ("N-ids", "V-ids", "V-http", "N-http")
BAGS = {"match", "unverified"}
INCOMPLETE = {"memory_limit", "oversized_rows", "oversized_bytes", "unsupported_bnode", "timeout"}
GRADES = ("match", "unverified", "incomplete")
JOINT = "phase N_ids V_ids N_http V_http positions selected"
SESSIONS = ("phase policy api match unverified incomplete matched_rows typed_with_blanks "
            "segments byte_stops peak_mib_ceil max_events oom oom_kill")
PANEL = {"gate": (30, 14, 14), "diagnostic": (82, 49, 48), "full": (2658, 1249, 1247)}
BUNDLE = {
    "TL_PHYSICAL": "chain=paid-pivots,product=anchors,sip=auto",
    "TL_CRJ_ANCHOR": "frontier", "TL_CRJ": "meeting", "TL_CRJ_SUPPORT": "bits",
    "TL_CRJ_BRIDGE": "bits", "TL_CRJ_CLOSED": "components", "TL_CRJ_SELECT": "bound",
    "TL_FACTOR_PATH": "both", "TL_CRJ_DISJOINT": "star-loop-guards",
    "TL_MEMORY_CHAIN": "paid-pivots",
}
LIMITS = dict(cache_mb=6144, memory_mb=1024, cgroup_memory_mb=12288, timeout=60, grace=2,
              startup_timeout=300, max_rows=100000, max_bytes=32 << 20)
PROFILE = dict(revision=762, system="Linux", architecture="x86_64", rust="1.100.0",
               cpu_set_size=8, rayon_threads=4, clients=1, planner_statistics=False,
               graph="derived-55-v1", triples=1253567798, blank_policy="isolated-v1",
               service_mib=13312, swap_bytes=0, oom_group=True, shared_boot=True,
               limits=LIMITS, N={}, V=BUNDLE, order=list(SWEEPS),
               trace_plan=["diagnostic"], temporary_dispatch_log=["diagnostic-V"])


def need(ok, what):
    if not ok:
        raise ValueError(what)


def dump(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def unique(pairs):
    result = dict(pairs)
    need(len(result) == len(pairs), "repeated object member")
    return result


def number(value):
    need(value.isascii() and value.isdigit() and str(int(value)) == value, "canonical integer")
    return int(value)


def counters(obj, keys):
    need(type(obj) is dict and obj.keys() == set(keys)
         and all(type(v) is int and 0 <= v < 2**63 for v in obj.values()), "counter schema")


def table(raw, fields):
    header = fields.split()
    text = raw.decode("ascii")
    lines = text.split("\n")
    need(lines[0] == "\t".join(header) and lines[-1] == "" and "\r" not in text,
         "TSV header or terminator")
    for line in lines[1:-1]:
        values = line.split("\t")
        need(len(values) == len(header), "TSV width")
        yield values


def frequencies(raw):
    result = {phase: [] for phase in PHASES}
    last = None
    for phase, *values, n, target in table(raw, JOINT):
        states = tuple(values)
        key = (PHASES.index(phase), states)
        need(last is None or last < key, "frequency order or duplicate")
        last = key
        permitted = BAGS | INCOMPLETE
        if phase == "gate":
            permitted = permitted - {"timeout", "unsupported_bnode"}
        need(set(states) <= permitted and not BAGS <= set(states), "outcome or reference conflict")
        need((phase == "full") == (target != "-"), "selection scope")
        count = number(n)
        selected = 0 if target == "-" else number(target)
        need(count > 0 and selected <= count and not (selected and "unverified" in states),
             "frequency weight or selection")
        result[phase].append((states, count, selected))
    return result


def pairs(cells):
    """Classify each joint cell before adding its mass. Never subtract API intersections."""
    margins = [Counter(), Counter()]
    together = Counter()
    for states, n, _ in cells:
        changes = []
        for j in (0, 1):
            a, b = states[2*j:2*j+2]
            margins[j][a + " -> " + b] += n
            changes.append(int(b == "match") - int(a == "match"))
        for name, yes in (
            ("gains", changes == [1, 1]), ("losses", changes == [-1, -1]),
            ("N_both", states[0] == states[2] == "match"),
            ("V_both", states[1] == states[3] == "match"),
            ("N_different_status", states[0] != states[2]),
            ("V_different_status", states[1] != states[3]),
            ("all_unverified", states == ("unverified",)*4),
        ):
            together[name] += n * yes
    return margins, together


def grades(cells, j):
    counts = Counter()
    for states, n, _ in cells:
        counts[states[j]] += n
    complete = sum(counts[k] for k in BAGS)
    grade = dict(match=counts["match"], unverified=counts["unverified"],
                 incomplete=sum(counts.values()) - complete, mismatch=0)
    status = {"ok": complete, **{k: v for k, v in counts.items() if k in INCOMPLETE}}
    return dict(grades=grade, statuses=status)


def panel(phase, cells):
    positions, refs, eligible = PANEL[phase]
    need(sum(n for _, n, _ in cells) == positions, "panel denominator")
    for label, cap in (("match", eligible), ("unverified", positions-refs)):
        need(sum(n for states, n, _ in cells if label in states) <= cap, "reference capacity")
    transitions, joint = pairs(cells)
    result = dict(positions=positions, assignments=4*positions, without_reference=positions-refs,
                  references=refs, above_row_cap=refs-eligible, eligible=eligible, paired=joint)
    for i, api in enumerate(APIS):
        left, right = (grades(cells, 2*i + j) for j in (0, 1))
        common = transitions[i]["match -> match"]
        a, b = left["grades"]["match"], right["grades"]["match"]
        gain, loss = b-common, a-common
        result[api] = dict(N=left, V=right, common=common, gains=gain, losses=loss,
                           only_this_api_gained=gain-joint["gains"],
                           only_this_api_lost=loss-joint["losses"],
                           changed_without_match=sum(n for states, n, _ in cells
                               if states[2*i] != states[2*i+1]
                               and "match" not in states[2*i:2*i+2]),
                           missing_eligible=dict(N=eligible-a, V=eligible-b),
                           transitions=transitions[i])
    if phase == "full":
        targets = [(s, t, 0) for s, _, t in cells if t]
        need(sum(n for _, n, _ in targets) == 11, "selection denominator")
        tables, both = pairs(targets)
        result["selected"] = dict(positions=11, paired_gains=both["gains"],
                                  paired_losses=both["losses"], ids=tables[0], http=tables[1])
    return result


def resources(raw, panels):
    expected = [(phase, *s.split("-")) for phase in PHASES for s in SWEEPS]
    total = Counter()
    for key, row in zip(expected, table(raw, SESSIONS), strict=True):
        phase, arm, api = key
        need(tuple(row[:3]) == key, "sweep order")
        fields = dict(zip(SESSIONS.split()[3:], map(number, row[3:]), strict=True))
        grade = panels[phase][api][arm]["grades"]
        status = panels[phase][api][arm]["statuses"]
        stops = status.get("oversized_bytes", 0) if api == "http" else 0
        need(all(fields[k] == grade[k] for k in GRADES), "grade reconciliation")
        need(fields["matched_rows"] <= grade["match"] * LIMITS["max_rows"]
             and fields["typed_with_blanks"] <= status["ok"], "answer aggregates")
        need(fields["segments"] == 1 + fields["byte_stops"] == 1 + stops, "worker accounting")
        need(0 < fields["peak_mib_ceil"] <= LIMITS["cgroup_memory_mb"]
             and fields["oom"] == fields["oom_kill"] == 0, "memory observations")
        for k in ("segments", "byte_stops", "oom", "oom_kill"):
            total[k] += fields[k]
        panels[phase][api][arm]["matched_rows"] = fields["matched_rows"]
    for p in panels.values():
        for arm in ARMS:
            if all(p[api][arm]["grades"]["match"] == p["paired"][arm+"_both"] for api in APIS):
                need(p["ids"][arm]["matched_rows"] == p["http"][arm]["matched_rows"],
                     "common verified population but different row totals")
    return total


def evidence(cells):
    """Counts are available on more assignments than complete comparable typed bags."""
    result = Counter()
    for states, n, _ in cells:
        typed = sum(k in BAGS for k in states)
        known = sum(k in BAGS or k == "oversized_rows" or
                    (j < 2 and k in {"oversized_bytes", "unsupported_bnode"})
                    for j, k in enumerate(states))
        result["count_seen"] += n * (known >= 1)
        result["repeated_counts"] += n * (known >= 2)
        result["bag_seen"] += n * (typed >= 1)
        result["repeated_bags"] += n * (typed >= 2)
    return result


def diagnostic(d, panel):
    need(set(d) == {"N", "V", "screen", "additions", "compiled", "controls", "equal_api_traces"}
         and (d["screen"], d["additions"], d["compiled"], d["controls"]) == (72, 10, 37, 2)
         and d["equal_api_traces"] == {"N": 82, "V": 82}, "diagnostic scope")
    plans = {"greedy", "path-star", "other", "anchored-chain", "path-factor",
             "path-factor-decline", "closed-components", "disjoint-star", "disjoint-loop-guards"}
    for arm in ARMS:
        raw = d[arm]
        need(set(raw) == {"compiled_grades", "requests_with_plan", "plan_occurrences", "handoffs",
                          "empty_proofs", "chains", "exact_positive_controls", "meeting_batches",
                          "meeting_fallbacks", "requests_with_batch"}, "diagnostic fields")
        need(all(type(raw[k]) is int and raw[k] >= 0 for k in
                 ("handoffs", "meeting_fallbacks", "exact_positive_controls", "requests_with_batch")),
             "diagnostic counters")
        compiled = raw["compiled_grades"]
        counters(compiled, GRADES)
        need(sum(compiled.values()) == d["compiled"] and
             all(compiled[k] <= panel[api][arm]["grades"][k] for api in APIS for k in GRADES),
             "compiled grades")
        marks, occurs = raw["requests_with_plan"], raw["plan_occurrences"]
        counters(marks, occurs)
        counters(occurs, marks)
        need(set(marks) <= plans and all(0 < marks[k] <= min(82, occurs[k]) for k in marks),
             "plan occupancy")
        need(raw["meeting_fallbacks"] == raw["handoffs"] == 0, "dispatch fallbacks or handoffs")
    stock, guard = d["N"], d["V"]
    need(stock["chains"] == stock["empty_proofs"] == stock["meeting_batches"] == {}
         and stock["requests_with_batch"] == stock["exact_positive_controls"] == 0,
         "unexpected stock activity")
    need(stock["plan_occurrences"].keys().isdisjoint({"disjoint-star", "disjoint-loop-guards"}),
         "stock disjoint proof marker")
    counters(guard["empty_proofs"], {"Exhausted", "empty_star"})
    for state, label in (("empty_star", "disjoint-star"), ("Exhausted", "disjoint-loop-guards")):
        need(guard["empty_proofs"][state] == guard["plan_occurrences"][label], "empty proof counts")
    batches = guard["meeting_batches"]
    counters(batches, {"eligible", "fixed", "unbound"})
    need(0 < guard["requests_with_batch"] <= min(sum(batches.values()), 82), "dispatch count")
    chain = guard["chains"]
    need(set(chain) == {"Complete", "WorkLimit", "RowLimit"}, "meter states")
    executions, stopped = {}, Counter()
    for reason, c in chain.items():
        counters(c, (*GRADES, "work", "staged_rows", "out"))
        n = executions[reason] = sum(c[k] for k in GRADES)
        cap, rows = n * (1 << 26), n * LIMITS["max_rows"]
        need(n > 0 and c["staged_rows"] < c["work"] <= cap and c["staged_rows"] <= rows,
             "meter bounds")
        if reason == "Complete":
            need(c["out"] == c["staged_rows"], "completed row accounting")
        else:
            need(c["out"] == 0, "staged output was published")
            if reason == "WorkLimit":
                need(c["work"] == cap, "work stop")
            else:
                need(c["staged_rows"] == rows and c["work"] < cap, "row stop")
            stopped.update({k: c[k] for k in GRADES})
    total = sum(executions.values())
    markers = guard["requests_with_plan"]["anchored-chain"]
    need(total == d["compiled"] <= markers and
         all(sum(c[k] for c in chain.values()) == guard["compiled_grades"][k] for k in GRADES)
         and guard["exact_positive_controls"] == d["controls"]
         and d["controls"] <= min(chain["Complete"]["match"], chain["Complete"]["out"]),
         "meter reconciliation")
    return dict(chain_events=total, outcomes=executions, chain_markers_without_meter=markers-total,
                final_grades_after_chain_stop=stopped, dispatch_batches=sum(batches.values()),
                dispatch_requests=guard["requests_with_batch"])


def verify_checks(checks, cells):
    counters(checks, ("source_files", "cold_starts", "attempts", "flagged", "full_disputes", "workers_sigterm",
                      "cross_phase_disputes", "full_count_seen", "full_repeated_counts",
                      "full_repeated_bags", "cross_phase_counts", "cross_phase_bags"))
    need(checks["cold_starts"] == 12 and checks["source_files"] == 41
         and checks["flagged"] == checks["full_disputes"] == checks["cross_phase_disputes"] == 0,
         "withheld admission or dispute")
    full = evidence(cells["full"])
    for key in ("count_seen", "repeated_counts", "repeated_bags"):
        need(full[key] == checks["full_" + key], "full consistency evidence")
    for category, field in (("counts", "count_seen"), ("bags", "bag_seen")):
        bound = sum(evidence(cells[p])[field] for p in ("gate", "diagnostic"))
        need(checks["cross_phase_" + category] <= bound, "cross-phase evidence bound")
    need(checks["cross_phase_bags"] <= checks["cross_phase_counts"], "cross-phase totals")
    return full


def load_inputs():
    return tuple((HERE / name).read_bytes() for name in ("joint.tsv", "sessions.tsv", "facts.json"))


def reject_float(_):
    raise ValueError("noninteger")


def replay(joint, sessions, facts):
    raw = json.loads(facts.decode("ascii"), object_pairs_hook=unique,
                     parse_float=reject_float, parse_constant=reject_float)
    need(facts == dump(raw) and set(raw) == {"checks", "diagnostic", "format",
         "panels", "profile", "selected"} and raw["format"] == "guard-coverage-v1",
         "fact format")
    need(dump(raw["profile"]) == dump(PROFILE) and raw["selected"] == 11, "frozen profile")
    expected = {phase: dict(positions=n, references=r, eligible=e)
                for phase, (n, r, e) in PANEL.items()}
    need(dump(raw["panels"]) == dump(expected), "frozen denominators")
    cells = frequencies(joint)
    panels = {phase: panel(phase, cells[phase]) for phase in PHASES}
    totals = resources(sessions, panels)
    full_checks = verify_checks(raw["checks"], cells)
    need(totals["segments"] == raw["checks"]["workers_sigterm"], "worker exits")
    mechanics = diagnostic(raw["diagnostic"], panels["diagnostic"])
    for api in APIS:
        gate = panels["gate"][api]
        need(gate["V"]["grades"]["match"] == 14 and gate["common"] >= 13
             and not gate["losses"] and gate["gains"] == gate["transitions"].get(
                 "memory_limit -> match", 0)
             and gate["N"]["matched_rows"] == gate["V"]["matched_rows"], "gate")
    total = sum(p["assignments"] for p in panels.values())
    need(total == raw["checks"]["attempts"] == 11080, "campaign assignments")
    return dict(assignments=total, panels=panels, workers=totals,
                full_evidence=full_checks, diagnostic_per_api=mechanics)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--emit", action="store_true", help="print the independently recomputed JSON")
    args = cli.parse_args()
    actual = replay(*load_inputs())
    output = dump(actual)
    if args.emit:
        sys.stdout.buffer.write(output)
        return
    need(output == (HERE / "summary.json").read_bytes(), "published aggregate differs")
    print("Verified", actual["assignments"], "assignments across three panels.")
    for phase in PHASES:
        result = actual["panels"][phase]
        print(phase, result["positions"], "positions", result["paired"]["gains"],
              "paired gains", result["paired"]["losses"], "paired losses")


if __name__ == "__main__":
    main()
