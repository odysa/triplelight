"""Tables from graded sessions and the registered block-level comparisons."""
from collections import Counter
from decimal import Decimal
from itertools import combinations, product

import bid_schema as s
from bid_report import FOCAL, PRIMARY
from lx_report import rate
from lx_schema import ABORTS, BODY, PIPE

LABELS = {"ids": "Embedded Rust", "http": "HTTP"}
SCOPES = ("common", "pair_specific", "focal")


def table(head, rows):
    yield head.replace(" ", "\t") + "\n"
    n = len(head.split())
    for row in rows:
        s.require(len(row) == n, "table width")
        yield "\t".join("NA" if v is None else str(v) for v in row) + "\n"


def failures(panel):
    """All calls missing a match, including completed wrong answers."""
    def entries():
        for z in panel:
            for i, r in enumerate(z["samples"]):
                if r["reference"] == "match":
                    continue
                w = z["workers"][r["start"] - 1]
                yield [z["block"], z["position"], i, z["mode"], z["cache"], z["policy"],
                       r["case"], r["status"], r["reference"], r.get(z["mode"] + "_ns"),
                       r["wall_ns"], r.get("http_status"), r.get("typed_rows"),
                       r.get("id_rows"), r.get("observed_rows"), r.get("bytes"),
                       int(r.get("aborted", False)), r["start"], r.get("worker_exit"),
                       w["worker_exit"], w["reason"], w["final"]["peak_bytes"]]
    return "".join(table(
        "block position call api cache arm case status reference primary_ns wall_ns "
        "http_status typed_rows id_rows observed_rows bytes aborted worker observed_exit "
        "final_exit reason peak_bytes", entries()))


def arms(panel, report):
    """Include empty status classes so each arm has the same denominator audit."""
    statuses = sorted(PIPE | BODY | ABORTS)

    def entries():
        for api, cache, arm in product(s.MODES, s.CACHES, s.ARMS):
            cell = report["strata"][api + "." + cache]
            z = cell["arms"][arm]
            times = [r.get(api + "_ns") for session in panel
                     if (session["mode"], session["cache"], session["policy"]) == (api, cache, arm)
                     for r in session["samples"]]
            ns = z["verified_primary"]
            s.require(len(times) == z["attempted"] == 120, "assignment denominator")
            s.require(sum(z["statuses"].values()) == 120, "status denominator")
            yield [api, cache, arm, 120, z["verified"], z["reference"].get("mismatch", 0),
                   z["reference"].get("incomplete", 0), z["common_primary"]["n"],
                   *[z["statuses"].get(k, 0) for k in statuses], times.count(None), times.count(0),
                   z["elapsed_ns"], z["total_bracket_ns"], z["verified_qps"],
                   rate(z["verified"], z["total_bracket_ns"]), ns["sum_ns"], ns["p50_ns"],
                   ns["p95_ns"], ns["p99_ns"], z["verified_max_ns"], z["wall_all"]["sum_ns"],
                   z["all_wall_max_ns"], z["max_worker_peak_bytes"], z["restarts"], z["pressure"],
                   z["kills"]]
    head = "api cache arm assigned verified mismatched incomplete common_matches "
    head += " ".join("status_" + k for k in statuses)
    head += (" missing_primary zero_primary driver_ns bracket_ns driver_qps outer_qps "
             "verified_ns p50_ns p95_ns p99_ns max_ns all_wall_ns all_wall_max_ns "
             "peak_bytes restarts max_events oom_kills")
    return "".join(table(head, entries()))


def pairs(report):
    for api, cache in product(s.MODES, s.CACHES):
        z = report["strata"][api + "." + cache]
        for a, b in combinations(s.ARMS, 2):
            yield [api, cache, a, b], z["common_cases"], z["contrasts"][b + "_vs_" + a]


def crossing_counts(pair, cases):
    count = Counter(t["candidate"] for t in pair["individual_gt_1_5x"] if t["case"] in cases)
    return [count["slower"], count["faster"]]


def contrasts(report):
    """The directions of all 66 comparisons are fixed by the assignment roster."""
    def entries():
        for key, common, p in pairs(report):
            available = p["by_case"][FOCAL]["n"]
            complete = p["pair_specific_cases"]
            base = key + [sum(t[v] for t in p["transitions"])
                          for v in ("attempted", "both_verified", "left_only", "right_only", "neither")]
            base += [*crossing_counts(p, s.CASES), available]
            for scope, cases in zip(SCOPES, (common, complete, [FOCAL] if available == 12 else [])):
                rec = p[scope] or {}
                omit = rec.get("leave_out_geomeans", {})
                yield [*base, scope, len(cases), 12 * len(cases), *crossing_counts(p, cases),
                       rec.get("geometric_mean"), rec.get("median"), rec.get("wins"),
                       rec.get("ties"), rec.get("losses"), omit.get("low"), omit.get("high"),
                       *rec.get("ratios", [None] * 12)]
    return "".join(table(
        "api cache control candidate assigned both control_only candidate_only neither "
        "available_slower available_faster focal_both scope queries pairs slower faster "
        "geomean median wins ties losses omit_low omit_high " +
        " ".join("b" + str(i) for i in s.BLOCKS), entries()))


def by_case(report):
    def entries():
        for key, common, p in pairs(report):
            for q in s.CASES:
                r = p["by_case"][q]
                t = [item for item in p["individual_gt_1_5x"] if item["case"] == q]
                zero = sum(x["left_ns"] == 0 or x["right_ns"] == 0 for x in t)
                n = r["n"]
                yield [*key, q, int(q in common), int(q in p["pair_specific_cases"]), 12, n,
                       r["left_ns"] if n else None, r["right_ns"] if n else None,
                       r["slower"], r["faster"], zero, (r["gt_1_5x_on_sums"] or "within") if n else None]
    return "".join(table(
        "api cache control candidate case common pair_complete assigned both "
        "control_ns candidate_ns slower faster zero_crossings on_sums", entries()))


def tails(report):
    def entries():
        for key, common, p in pairs(report):
            for x in p["individual_gt_1_5x"]:
                q, a, b = x["case"], x["left_ns"], x["right_ns"]
                yield [*key, x["block"], q, int(q in common), int(q in p["pair_specific_cases"]),
                       a, b, x["candidate"], int(a == 0 or b == 0)]
    return "".join(table(
        "api cache control candidate block case common pair_complete "
        "control_ns candidate_ns candidate_direction zero_operand", entries()))


def number(x, divisor=1):
    return "—" if x is None else format(Decimal(x) / divisor, ".4f")


def tr(*values):
    return "| " + " | ".join(map(str, values)) + " |"


def header(columns):
    return ["", tr(*columns), tr(":---", *(["---:"] * (len(columns) - 1)))]


def describe(rec):
    rec = rec or {}
    bounds = rec.get("leave_out_geomeans")
    span = "—" if not bounds else number(bounds["low"]) + "–" + number(bounds["high"])
    return [number(rec.get("geometric_mean")), number(rec.get("median")),
            "{wins}/{ties}/{losses}".format(**rec) if rec else "—", span]


def markdown(report):
    out = ["# Native pricing results", "",
           "The assigned denominator is 576 sessions and 5,760 requests. Every arm has "
           "120 attempts per panel. The two rates divide verified requests by the sum "
           "of driver seconds and the sum of outer bracket seconds respectively. Both "
           "include time spent on unsuccessful calls.", "",
           "Each percentile and maximum uses that arm’s verified primary clocks in "
           "milliseconds. Peak is the largest worker cgroup charge in MiB. Timeouts "
           "combine engine and client deadlines here. [Failures](failures.tsv) separates "
           "them and includes every other call missing a match.", "",
           "The primary ratio divides calibrated0-meeting time by calibrated-meeting "
           "time. Values above one favor calibrated-meeting. Each block compares sums "
           "on the stated queries. W/T/L counts strict wins, ties and losses across 12 "
           "blocks. The range drops one block at a time from the geometric mean. "
           "The last column counts individual candidate slowdowns beyond 1.5× and "
           "gives the number of paired calls in the cohort."]
    if report["reference"].get("mismatch"):
        out += ["", "**Correctness gate failed. Treat every comparison as diagnostic only.**"]
    for m, c in product(s.MODES, s.CACHES):
        cell = report["strata"][m + "." + c]
        a, b = PRIMARY
        p = cell["contrasts"][b + "_vs_" + a]
        common = cell["common_cases"]
        focal_n = p["by_case"][FOCAL]["n"]
        names = ", ".join(q.split("/")[1] for q in common) or "none"
        out += ["", "## " + LABELS[m] + ", " + c, "",
                f"Common query numbers are {names}. The primary arms both verified "
                f"/143 in {focal_n} of 12 blocks."]
        out += header(["Arm", "Verified", "Timeouts", "Driver req/s", "Outer req/s",
                       "p50", "p95", "p99", "Max", "Peak"])
        for arm in s.ARMS:
            z = cell["arms"][arm]
            count = z["verified"]
            deadlines = sum(z["statuses"].get(k, 0) for k in ("timeout", "client_timeout"))
            ns = z["verified_primary"]
            times = [ns["p50_ns"], ns["p95_ns"], ns["p99_ns"], z["verified_max_ns"]]
            out.append(tr(arm, f"{count}/120", deadlines, number(z["verified_qps"]),
                          number(rate(count, z["total_bracket_ns"])),
                          *(number(n, 10**6) for n in times), number(z["max_worker_peak_bytes"], 1 << 20)))
        out += header(["Primary cohort", "Queries", "Geo. mean", "Median", "W/T/L",
                       "Omit one", "Slower / calls"])
        for label, scope, cases in (("Common", "common", common),
                                    ("Pair", "pair_specific", p["pair_specific_cases"]),
                                    ("/143", "focal", [FOCAL] if p["focal"] else [])):
            slow = crossing_counts(p, cases)[0]
            tail = f"{slow}/{12 * len(cases)}" if cases else "—"
            out.append(tr(label, len(cases), *describe(p[scope]), tail))
        available = sum(r["n"] for r in p["by_case"].values())
        slow, fast = crossing_counts(p, s.CASES)
        out += ["", f"Across all {available} available paired matches, including partial "
                f"series, {slow} crossed the slower threshold and {fast} crossed "
                "the faster threshold. See [query details](cases.tsv) for zero clocks."]
    return "\n".join(out) + "\n"
