"""Render a reviewed W4 public block. Requires the external roster pin."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
from io import StringIO
from itertools import combinations
import json
from pathlib import Path
import sys

GATE = "fbb003f49fe6b1fe718067535b958444f8d8bf1a6906fc0f8f70ea1cf30af4bc"
V3 = "c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504"
ENGINE = "83eafe4243f60b9a3620b5d4ee3261bd68a6db89"
COLLECTOR = "cc91d7340ccad7c86b2ac8728429a996798c97cde4f3b1208e57b659ae22b7e1"
ORDER = ["P-ids", "X-ids", "X-http", "P-http"]
MODES = ["ids", "http"]
INTERFACE = {"ids": "IDs", "http": "HTTP"}
PANEL = ("multiple_bgps/171", "c2rpqs/273", "paths/201", "multiple_bgps/139",
         "c2rpqs/6", "c2rpqs/462", "c2rpqs/217", "paths/128", "c2rpqs/464",
         "c2rpqs/176", "c2rpqs/152")
MATCH = "verified_match"
TYPED = {MATCH, "no_reference", "mismatch"}
TAGS = {"match": MATCH, "mismatch": "mismatch", "unverified": "no_reference"}
BASE = dict(chain="paid-pivots", product="anchors", sip="auto", anchor="frontier", crj="meeting")
EXTRA = dict(bridge="bits", closed="components", support="bits", crj_select="bound", path_factor="both", disjoint="1")
ARMS = dict(P={**BASE, **dict.fromkeys(EXTRA)}, X={**BASE, **EXTRA})
LIMITS = dict(cache_mib=6144, memory_mib=1024, max_rows=100000, max_bytes=33554432, timeout_s=60,
              grace_s=2, cgroup_v2={"memory.max": 12884901888, "memory.swap.max": 0, "memory.oom.group": 1})


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def read(root, name, pin):
    path = root / name
    need(path.is_file() and not path.is_symlink(), "missing public input")
    raw = path.read_bytes()
    need(digest(raw) == pin, "public input digest mismatch")
    return raw


def group(keys):
    return {"n": len(keys), "ids_sha256": digest(encoded(keys))}


def order(suite):
    sizes = dict(single_bgps=280, multiple_bgps=681, opts=498, paths=660, c2rpqs=539)
    rank = lambda k: digest(k.encode("ascii"))
    result = []
    for family, n in sizes.items():
        group_keys = sorted((f"{family}/{i}" for i in range(1, n+1)), key=rank)
        result += group_keys[:6] if suite == "gate" else group_keys
    return sorted(result, key=rank)


def distribution(numbers):
    data = sorted(numbers)
    n = len(data)
    return dict(n=n, total=sum(data), **{f"p{p}": (data[(p*n - 1)//100] if n else None) for p in (50, 95, 99)})


def contrast(left, right, keys, field):
    a, b = [[run[key][field] for key in keys] for run in (left, right)]
    need(all(type(x) is int and x > 0 for x in a+b), "bad complete clock")
    deltas = [y-x for x, y in zip(a, b, strict=True)]
    result = dict(clock=field, support=group(keys), P=distribution(a), X=distribution(b),
                  X_minus_P=distribution(deltas), faster=sum(d < 0 for d in deltas),
                  slower=sum(d > 0 for d in deltas), ties=deltas.count(0),
                  over_1_5x=[k for k, x, y in zip(keys, a, b, strict=True) if 2*y > 3*x])
    worst = sorted((i for i, n in enumerate(deltas) if n > 0), key=lambda i: (-deltas[i], keys[i]))[:5]
    return result, [dict(case=keys[i], P_ns=a[i], X_ns=b[i], delta_ns=deltas[i],
                         rows=left[keys[i]]["typed"][0]) for i in worst]


def sensitivity(left, right, keys, field):
    """Use the larger clock to rank pairs, retaining both halves or neither."""
    ordered = sorted(keys, key=lambda k: (-max(left[k][field], right[k][field]), k))
    removed = (len(keys) + 99) // 100
    delta = [right[k][field] - left[k][field] for k in ordered]
    total = sum(delta)
    return dict(omitted=ordered[:removed], remaining=len(delta)-removed,
                remaining_delta_ns=sum(delta[removed:]),
                leave_one_min_ns=total-max(delta) if delta else None,
                leave_one_max_ns=total-min(delta) if delta else None)


def load(root, pin, suite):
    need(suite in ("gate", "full") and (suite == "gate") == (pin == GATE),
         "a fixture cannot be used as the full result")
    roster = json.loads(read(root, "roster.json", pin))
    seal = roster["seal"]
    reg = seal["registration"]
    need(roster["format"] == "wdbench-w4-star-roster-v1" and roster["suite"] == reg["suite"] == suite
         and roster["campaign_sha256"] == digest(encoded(seal)) and reg["requested"] == ARMS
         and reg["order"] == ORDER and reg["reference_sha256"] == V3
         and reg["collector_sha256"] == COLLECTOR, "wrong W4 registration")
    files = {f: read(root, f, roster["public_sha256"][f]) for f in
             ("compare.json", "dispositions.tsv", "shapes.json", "supplement.json")}
    comparison = json.loads(files["compare.json"])
    need(comparison["format"] == "wdbench-w4-star-v1" and comparison["suite"] == suite
         and comparison["order"] == ORDER and comparison["reference_sha256"] == V3, "wrong comparison")
    rows = list(csv.DictReader(StringIO(files["dispositions.tsv"].decode()), delimiter="\t"))
    keys = [row["case"] for row in rows]
    need(keys == order(suite) and group(keys) == comparison["scheduled"]
         and comparison["assignments"] == 4 * len(keys), "assignment order or denominator")
    need(all(row["primary_v3"] in ("0", "1") for row in rows), "invalid reference marker")
    for value, label in (("1", "primary"), ("0", "no_primary")):
        need(group([row["case"] for row in rows if row["primary_v3"] == value]) == comparison[label],
             "wrong reference cohort")
    need(suite != "full" or comparison["primary"]["n"] == 1249, "different V3 denominator")
    ledgers, binaries, deployments = {}, {}, set()
    for slot in ORDER:
        arm, mode = slot.split("-")
        raw = read(root, slot + ".json.gz", seal["slots"][slot]["archive_sha256"])
        pack = json.loads(gzip.decompress(raw))
        cfg = pack["config"]
        need(cfg["source_revision"] == ENGINE and cfg["requested"] == ARMS[arm] and cfg["suite"] == suite
             and cfg["isolate_policies"] is True and cfg["dispatch_log"] is False
             and cfg["reference_sha256"] == V3 and cfg["blank_node_check"] == "isolated-v1"
             and cfg["collector_sha256"] == reg["collector_sha256"]
             and all(cfg[key] == expected for key, expected in LIMITS.items())
             and list(cfg["binaries"]) == [mode] and cfg["phase"] == "timing"
             and cfg["query_manifest_sha256"] == reg["schedule_sha256"], "wrong worker or suite")
        deployments.add((cfg["manifest_sha256"], cfg["boot_sha256"], cfg["collector_sha256"]))
        need(binaries.setdefault(mode, cfg["binaries"][mode]) == cfg["binaries"][mode], "worker changed")
        ledger = pack["samples"]
        need([r["case"] for r in ledger] == keys[:len(ledger)] and all(r["mode"] == mode for r in ledger),
             "missing, interleaved or unexpected assignment")
        ledgers[slot] = {r["case"]: r for r in ledger}
    need(len(deployments) == 1 and next(iter(deployments))[0] == comparison["store"], "changed deployment")
    return comparison, rows, ledgers, json.loads(files["supplement.json"])


def summarize(root, pin, suite):
    source, records, ledgers, supplemental = load(root, pin, suite)
    keys = [r["case"] for r in records]
    labels, runs = {}, {}
    for slot, ledger in ledgers.items():
        status = labels[slot] = {}
        for item in records:
            k = item["case"]
            row = ledger.get(k)
            outcome = "unattempted" if row is None else row["status"]
            if outcome == "ok":
                outcome = TAGS[row["reference"]]
                need((outcome == "no_reference") == (item["primary_v3"] == "0"), "grade coverage drift")
            need(outcome == item[slot], "disposition mismatch")
            status[k] = outcome
        counts = Counter(status.values())
        official = source["runs"][slot]
        attempted = len(ledger)
        complete = sum(counts[x] for x in TYPED)
        checked = dict(selected=len(keys), attempted=attempted, unattempted=len(keys)-attempted,
                       complete=complete, correct=counts[MATCH], failed_attempts=attempted-complete, outcomes=counts,
                       all_attempt_wall_ns=distribution(r["wall_ns"] for r in ledger.values()))
        need(all(official["timing"][key] == val for key, val in checked.items()), "run counts disagree")
        by_reference = {label: Counter(status[r["case"]] for r in records if r["primary_v3"] == mark)
                        for label, mark in (("primary_v3", "1"), ("no_primary", "0"))}
        need(official["by_reference"] == by_reference, "reference partition drift")
        runs[slot] = dict(**checked, cold=official["residency"]["observed_cold"],
                          by_reference=by_reference, memory=official["memory"], audit=official["audit"],
                          funnel=official["timing"]["funnel"], censoring=official["timing"]["censoring"],
                          capped_verified_sensitivity=official["timing"]["capped_verified_sensitivity"])
    masks = defaultdict(list)
    conflicts = []
    for r in records:
        k = r["case"]
        for prefix, states in (("complete", TYPED), ("verified", {MATCH})):
            mask = "".join(str(int(labels[s][k] in states)) for s in ORDER)
            need(mask == r[prefix + "_mask"], "case mask mismatch")
            masks[prefix + "_" + mask].append(k)
        signatures = {(*ledgers[s][k]["typed"], ledgers[s][k].get("blank_nodes", 0))
                      for s in ORDER if labels[s][k] in TYPED}
        need(r["typed_conflict"] == str(int(len(signatures) > 1)), "case dispute mismatch")
        if len(signatures) > 1:
            conflicts.append(k)
    masks.setdefault("verified_1111", [])  # The public reducer keeps even an empty common cohort.
    need({k: group(v) for k, v in masks.items()} == source["masks"]
         and sorted(conflicts) == source["typed_conflicts"], "disagreement or cohort drift")
    common = [k for k in keys if all(by_case[k] == MATCH for by_case in labels.values())]
    need(group(common) == source["masks"]["verified_1111"], "common support drift")
    need(set(common).isdisjoint(conflicts), "conflicting common answers")
    pairs, timing = {}, {}
    for name, pair in source["pairs"].items():
        left, right = name.split("/")
        a, b = labels[left], labels[right]
        transitions = Counter(a[k] + "->" + b[k] for k in keys)
        need(dict(transitions) == pair["transitions"], "transition counts")
        record = pairs[name] = dict(transitions=transitions, different_answers=pair["different_answers"],
                                    count_disputes=pair["count_disputes"])
        for field, states in (("matches", {MATCH}), ("completion", TYPED)):
            for change, first, last in (("gained", a, b), ("lost", b, a)):
                event = change + "_" + field
                ids = [k for k in keys if first[k] not in states and last[k] in states]
                need(ids == pair[event], "gain or loss set")
                record[event] = ids
            record[field + "_net"] = len(record["gained_" + field]) - len(record["lost_" + field])
            record[field + "_both"] = sum(a[k] in states and b[k] in states for k in keys)
            record[field + "_neither"] = sum(a[k] not in states and b[k] not in states for k in keys)
    need({frozenset(k.split("/")) for k in pairs} == {frozenset(p) for p in combinations(ORDER, 2)}
         and len(pairs) == 6, "incomplete pair roster")
    for slot in ORDER:
        for label, n in (("pairs", 2), ("witness", 14)):
            result = supplemental["results"][slot][label]
            scheduled = result["schedule"]["n"]
            need(scheduled == result["attempted"]["assigned"] + len(result["unattempted"])
                 and (scheduled == n if suite == "full" else scheduled <= n), "HDT denominator")
    need(bool(source["issues"]) == (source["timing"] is None), "unexplained clock suppression")
    if source["timing"] is not None:
        need(not source["issues"] and not source["typed_conflicts"] and not source["count_conflicts"],
             "timing exposed after a primary issue")
        for mode in MODES:
            a, b = "P-"+mode, "X-"+mode
            matched = [k for k in keys if labels[a][k] == labels[b][k] == MATCH]
            timing[mode] = {}
            for kind, cohort, clock in (("paired_native_ns", matched, mode+"_ns"),
                                        ("paired_wall_ns", matched, "wall_ns"),
                                        ("common_four_native_ns", common, mode+"_ns")):
                checked, worst = contrast(ledgers[a], ledgers[b], cohort, clock)
                need(checked == source["timing"][mode][kind], "paired latency mismatch")
                influence = sensitivity(ledgers[a], ledgers[b], cohort, clock)
                timing[mode][kind] = dict(**checked, worst=worst, sensitivity=influence)
    crosswalk = {}
    if suite == "full":
        need(set(PANEL) <= {r["case"] for r in records if r["primary_v3"] == "1"}, "lost panel ID")
        crosswalk = {k: {s: labels[s][k] for s in ORDER} for k in PANEL}
    return dict(schema="w4-note-v1", suite=suite, roster_sha256=pin, order=ORDER, runs=runs, pairs=pairs,
                worker_revision=ENGINE, collector_sha256=COLLECTOR, reference_sha256=V3, controls=ARMS, limits=LIMITS,
                reference_limits=crosswalk,
                timing=timing, supplement=supplemental, **{k: source[k] for k in
                ("scheduled", "primary", "no_primary", "assignments", "masks", "issues", "typed_conflicts",
                 "count_conflicts")})


def table(lines, headers, rows):
    def row(values):
        lines.append("| " + " | ".join("—" if v is None else str(v) for v in values) + " |")
    row(headers)
    row(["---"] * len(headers))
    for values in rows:
        need(len(values) == len(headers), "table width changed")
        row(values)
    lines.append("")


def comparisons(lines, doc):
    lines += ["## Changes on the same case IDs", "",
              "A gain appears only under X and a loss only under P. Net is gains minus losses. "
              "Both, gained, lost and neither partition the scheduled IDs in each row.", ""]
    changes, transitions = [], {}
    for mode in MODES:
        pair = doc["pairs"][f"P-{mode}/X-{mode}"]
        transitions[mode] = pair["transitions"]
        for key, label in (("completion", "Typed completion"), ("matches", "V3 match")):
            changes.append([INTERFACE[mode], label, pair[key+"_both"], len(pair["gained_"+key]),
                            len(pair["lost_"+key]), f'{pair[key+"_net"]:+d}', pair[key+"_neither"]])
    table(lines, ["Interface", "Criterion", "Both", "Gained", "Lost", "Net", "Neither"], changes)
    lines += ["The following rows show every changed disposition, including changes between refusal reasons.", ""]
    names = sorted(set().union(*transitions.values()))
    changed = [[a, b, *(transitions[m].get(name, 0) for m in MODES)]
               for name in names for a, b in [name.split("->")] if a != b]
    if changed:
        table(lines, ["P outcome", "X outcome", "IDs", "HTTP"], changed)
    else:
        lines += ["No disposition changed.", ""]
    for mode in MODES:
        pair = doc["pairs"][f"P-{mode}/X-{mode}"]
        for change in ("gained", "lost"):
            ids = pair[change + "_matches"]
            if ids:
                tail = f" and {len(ids)-6} more" if len(ids) > 6 else ""
                lines += [f'{INTERFACE[mode]} {change} V3 matches on {", ".join(ids[:6])}{tail}.', ""]


def latencies(lines, timing):
    lines += ["## Matched latency", ""]
    if not timing:
        lines += ["The primary audit withheld paired timing. See the issue list above.", ""]
        return
    lines += ["Each figure is an integer number of nanoseconds. Each pair uses the same IDs with matching "
              "primary answers in both arms on that interface. The four-way view restricts both interfaces "
              "to the same verified IDs. The native IDs clock ends before serialization. HTTP includes transfer. "
              "Request wall time is a separate measurement. No clocks are added together.", "",
              "For each signed difference, subtract P from X on that ID before taking the nearest rank "
              "at p50, p95 or p99. A positive difference means X took longer. Timeouts, output caps, "
              "memory refusals and other missing verified answers have no imputed latency.", ""]
    stats, signs, top = [], [], []
    for mode in MODES:
        for name, label in (("paired_native_ns", "Pair native"), ("paired_wall_ns", "Pair wall"),
                            ("common_four_native_ns", "Four-way native")):
            obs = timing[mode][name]
            n = obs["support"]["n"]
            for key in ("P", "X", "X_minus_P"):
                val = obs[key]
                stats.append([INTERFACE[mode], label, n, "X − P" if key == "X_minus_P" else key,
                              val["p50"], val["p95"], val["p99"], val["total"]])
            signs.append([INTERFACE[mode], label, n, obs["faster"], obs["ties"], obs["slower"], len(obs["over_1_5x"])])
            if name == "paired_native_ns":
                for r in obs["worst"]:
                    top.append([INTERFACE[mode], r["case"], r["rows"], r["P_ns"], r["X_ns"], r["delta_ns"]])
    table(lines, ["Interface", "Support and clock", "N", "Series", "p50", "p95", "p99", "Sum"], stats)
    table(lines, ["Interface", "Support and clock", "N", "X faster", "Ties", "X slower", "X > 1.5 × P"], signs)
    lines += ["### Sensitivity to the slowest pairs", "",
              "For this diagnostic only, remove the slowest 1% of paired matches, rounded up. "
              "Rank pairs by their larger native latency, breaking ties by ID. The last two columns "
              "give the range of total changes when omitting just one pair from the original sample.", ""]
    influence = []
    for mode in MODES:
        row = timing[mode]["paired_native_ns"]["sensitivity"]
        influence.append([INTERFACE[mode], len(row["omitted"]), row["remaining"], row["remaining_delta_ns"],
                          row["leave_one_min_ns"], row["leave_one_max_ns"]])
    table(lines, ["Interface", "Omitted", "Kept", "Kept X − P (ns)", "Min (ns)", "Max (ns)"], influence)
    lines += ["### Largest additional native latencies", "",
              "Up to five positive delays per interface appear below, ranked by signed delay with public ID "
              "as the tie breaker. Each is one paired observation. The JSON includes the other two views.", ""]
    if top:
        table(lines, ["Interface", "Public ID", "Answer rows", "P (ns)", "X (ns)", "X − P (ns)"], top)
    else:
        lines += ["No pair had a positive native delay.", ""]


def caution(doc):
    return bool(doc["issues"] or doc["typed_conflicts"] or doc["count_conflicts"]
                or doc["supplement"]["conflicts"] or any(r["unattempted"] or r["outcomes"].get("mismatch")
                or r["outcomes"].get("invalid_answer") for r in doc["runs"].values()))


def overview(doc):
    lines = []
    for mode in MODES:
        p, x = (doc["runs"][f"{arm}-{mode}"] for arm in ("P", "X"))
        pair = doc["pairs"][f"P-{mode}/X-{mode}"]
        text = (f"**{INTERFACE[mode]}.** P completed {p['complete']:,} typed answers and X completed "
                f"{x['complete']:,}. V3 matches went from {p['correct']:,} to {x['correct']:,}, "
                f"with {len(pair['gained_matches'])} gains and {len(pair['lost_matches'])} losses.")
        if doc["timing"] and pair["matches_both"]:
            view = doc["timing"][mode]["paired_native_ns"]
            text += (f" On {pair['matches_both']:,} shared V3 matches the median paired native "
                     f"change was {view['X_minus_P']['p50']:+,} ns (X minus P). "
                     f"X took over 1.5 times as long as P on {len(view['over_1_5x'])} of those cases.")
        lines += [text, ""]
    return lines


def markdown(doc):
    lines = []
    if doc["suite"] == "gate":
        lines += ["# W4 gate fixture", "",
                  "**Arithmetic and layout check only. These cases recur in the full schedule. "
                  "Keep this fixture out of full-run totals and conclusions.**", ""]
    else:
        lines += ["# WDBench expanded policy comparison", ""]
    if caution(doc):
        lines += ["**Hold for review. Preserve incomplete runs and disputes.**", ""]
    n, primary, absent = (doc[k]["n"] for k in ("scheduled", "primary", "no_primary"))
    lines += [f"The four ordered runs cover {n:,} scheduled IDs each and {doc['assignments']:,} assignments "
              f"in total. The isolated V3 reference covers {primary:,} IDs and leaves {absent:,} ungraded. "
              f"The four runs share {doc['masks']['verified_1111']['n']:,} verified IDs.", ""]
    if doc["suite"] == "full" and not caution(doc):
        lines += overview(doc)
    lines += ["The order was P-ids, X-ids, X-http, P-http. P requested paid pivots, anchor product, automatic "
              "SIP, frontier handoff and meeting CRJ. X added bit support and bridge, component closure, "
              "bound selection, both path factors and the star guard alone. Both ran the same worker per "
              "interface. Timing mode records requests without proof traces.", "",
              "The query budget was 1 GiB with a 6 GiB cache and 12 GiB worker limit. Each request had "
              "60 seconds plus 2 seconds of grace and output caps of 100,000 rows and 32 MiB. The cold "
              "indicator describes the start of the sweep. Later requests can reuse cached pages. "
              "A single ordered block cannot separate order, run variance or individual option effects.", "",
              "## Outcomes", "",
              "Typed completions include matches, mismatches and complete bags without a primary reference. "
              "A row count alone earns no typed credit. A failed attempt produced no complete typed bag. "
              "Memory and output limits describe this "
              "protocol. They provide no direct measure of language support.", ""]
    runs = doc["runs"]
    cold = {True: "Yes", False: "No", None: "Unknown"}
    table(lines, ["Run", "Assigned", "Attempted", "Unattempted", "Typed", "V3 match", "Failed attempts",
                  "Cold start", "Peak worker bytes"],
          [[s, r["selected"], r["attempted"], r["unattempted"], r["complete"], r["correct"],
            r["failed_attempts"], cold[r["cold"]], r["memory"]["max_worker_peak_bytes"]]
           for s, r in ((s, runs[s]) for s in ORDER)])
    statuses = sorted({x for r in runs.values() for x in r["outcomes"]} |
                      {MATCH, "mismatch", "no_reference", "invalid_answer", "memory_limit",
                       "oversized_rows", "oversized_bytes", "timeout", "client_timeout", "unattempted",
                       "unsupported", "unsupported_bnode", "worker_oom", "transport_error"})
    table(lines, ["Raw disposition", *ORDER],
          [[x, *(runs[s]["outcomes"].get(x, 0) for s in ORDER)] for x in statuses])
    lines += [f"Across all six pairs, {len(doc['typed_conflicts'])} distinct IDs had different typed answers "
              f"and {len(doc['count_conflicts'])} had count disputes. Primary audit flags total {len(doc['issues'])}.",
              ""]
    if doc["issues"]:
        lines += [", ".join(doc["issues"]), ""]
    comparisons(lines, doc)
    latencies(lines, doc["timing"])
    if doc["reference_limits"]:
        lines += ["## W4 outcomes on the W5 diagnostic IDs", "",
                  "These 11 cases were selected after stock IDs memory refusals. Each is already included "
                  "in the full denominator above. W5 traced proof activity under other configurations. "
                  "W4 gives outcomes only and cannot establish which proof ran.", ""]
        table(lines, ["Public ID", *ORDER],
              [[k, *(doc["reference_limits"][k][s] for s in ORDER)] for k in PANEL])
    extra = doc["supplement"]
    lines += ["## Supplemental HDT checks", "",
              "These later commitments cannot change the V3 denominator, labels or timing cohorts. "
              f"The oversized oracle at {extra['oversized_oracle']} is excluded. "
              f"The audit flagged {len(extra['conflicts'])} run and group combinations.", ""]
    aux = []
    for slot in ORDER:
        for key in ("pairs", "witness"):
            row = extra["results"][slot][key]
            observed = row["attempted"]
            aux.append([slot, key, row["schedule"]["n"], observed["assigned"], len(row["unattempted"]),
                        observed["complete"], observed["agreed"], len(observed["disagreements"]),
                        len(observed["count_disputes"])])
    table(lines, ["Run", "Group", "Selected", "Attempted", "Unattempted", "Typed", "Agreed",
                  "Disagreements", "Count disputes"], aux)
    lines += ["[The machine-readable summary](summary.json) includes every gain and loss, transitions "
              "across all six pairs, refusal counts by reference availability and timeout bounds. "
              "When the audit permits timing, it also lists all IDs over the 1.5× threshold.", "",
              f"Source roster SHA-256 {doc['roster_sha256']}", "", f"Worker revision {ENGINE}", ""]
    return "\n".join(lines).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--suite", choices=("gate", "full"), required=True)
    parser.add_argument("--sha256", required=True, help="independently recorded roster SHA-256")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--output", type=Path, help="fresh report directory outside the bundle")
    target.add_argument("--check", type=Path, help="rebuild in memory and compare both files")
    args = parser.parse_args()
    doc = summarize(args.bundle, args.sha256, args.suite)
    files = {"results.md": markdown(doc), "summary.json": encoded(doc)}
    dest = args.output or args.check
    need(not dest.resolve().is_relative_to(args.bundle.resolve()), "separate report directory required")
    if args.output:
        dest.mkdir(mode=0o700)
    else:
        need(set(files) == {p.name for p in dest.iterdir()}, "unexpected report inventory")
    for name, raw in files.items():
        if args.output:
            (dest / name).write_bytes(raw)
        else:
            read(dest, name, digest(raw))
    print(json.dumps({"suite": args.suite, "review_required": caution(doc),
                      "sha256": {k: digest(b) for k, b in files.items()}}, sort_keys=True))
    return int(caution(doc))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, IndexError, TypeError, OSError, EOFError) as err:
        detail = str(err) if type(err) is ValueError else type(err).__name__
        print("Rejected W4 report —", detail, file=sys.stderr)
        sys.exit(2)
