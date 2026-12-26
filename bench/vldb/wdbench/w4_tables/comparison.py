"""Join already replayed public W1 and W4 blocks. No graph, raw logs or external services."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys


W1_PIN = "acf975ecd66ded172658fc488fd89b431630030f9f056112fe9ba6454e256930"
FOUR_PIN = "faef4e2566606dc72b2a602500e3c62c2dee30a119fd501330d02a758602064d"
V3 = "c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504"
W4_COLLECTOR = "cc91d7340ccad7c86b2ac8728429a996798c97cde4f3b1208e57b659ae22b7e1"
BUDGET = dict(cache_mib=6144, memory_mib=1024, max_rows=100000, max_bytes=33554432, timeout_s=60, grace_s=2,
              rayon_num_threads="4", stats=False, cgroup_v2={"memory.max": 12884901888, "memory.swap.max": 0,
                                                         "memory.oom.group": 1})
HORIZON = (BUDGET["timeout_s"] + BUDGET["grace_s"]) * 10**9
GRAPH = ("dataset", "graph_variant", "source_hdt_sha256", "mapping_sha256", "expected_triples",
         "reference_variant", "cross_variant", "graph_check", "system")
ORDERS = {"W1": ["A-ids", "P-ids", "P-http", "A-http"], "W4": ["P-ids", "X-ids", "X-http", "P-http"]}
ARMS = ("W1/A", "W1/P", "W4/P", "W4/X")
MODES = ("ids", "http")
STEPS = ("W1", "repeat_P", "W4")
EXTRA = dict(bridge="bits", support="bits", closed="components", crj_select="bound",
             path_factor="both", disjoint="1")
MATCH = "verified_match"
COMPLETE = {MATCH, "mismatch", "no_reference"}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def digest(raw):
    return sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def read(root, file, pin):
    path = root / file
    need(path.is_file() and not path.is_symlink(), "expected regular public file")
    raw = path.read_bytes()
    need(digest(raw) == pin, "input digest mismatch")
    return raw


def cohort(ids):
    return dict(n=len(ids), ids_sha256=digest(encode(ids)))


def status(r):
    if r is None:
        return "unattempted"
    if r["status"] == "ok":
        return {"match": MATCH, "unverified": "no_reference", "mismatch": "mismatch"}[r["reference"]]
    return r["status"]


def identity(slot, cfg, one):
    """Bridge the two collector schemas through the externally pinned W1 worker."""
    arm, mode = slot.split("-")
    ref = one["slots"]["P-" + mode]
    treatment = one["requested"]["P"]
    p = dict(treatment["physical"], anchor=treatment["crj_anchor"], crj=treatment["crj"])
    expected = dict(p, **(EXTRA if arm == "X" else dict.fromkeys(EXTRA)))
    need(arm in ("P", "X") and cfg["suite"] == "full" and cfg["requested"] == expected
         and cfg["collector_sha256"] == W4_COLLECTOR and cfg["phase"] == "timing"
         and cfg["isolate_policies"] is True and cfg["reference_sha256"] == V3,
         "W4 treatment, collector or reference")
    need(cfg["source_revision"] == ref["source_revision"] and cfg["binaries"] == {mode: ref["worker_sha256"]},
         "changed P worker")


def schedule(rows, keys, mode):
    need([r["case"] for r in rows] == keys[:len(rows)] and all(r["mode"] == mode for r in rows),
         "not the same ordered assignment prefix")
    return dict(zip(keys, rows))


def inputs(left, right, pin):
    one = json.loads(read(left, "roster.json", W1_PIN))
    four = json.loads(read(left, "four.json", FOUR_PIN))
    roster = json.loads(read(right, "roster.json", pin))
    seal = roster["seal"]
    reg = seal["registration"]
    need(one["reference_sha256"] == V3 and four["roster_sha256"] == W1_PIN and four["order"] == ORDERS["W1"]
         and four["primary_references"] == 1249, "wrong W1 cohort")
    need(roster["format"] == "wdbench-w4-star-roster-v1" and digest(encode(seal)) == roster["campaign_sha256"]
         and roster["suite"] == reg["suite"] == "full" and reg["order"] == ORDERS["W4"]
         and reg["reference_sha256"] == V3 and reg["collector_sha256"] == W4_COLLECTOR
         and reg["schedule_sha256"] == one["query_manifest_sha256"], "wrong W4 campaign")
    hashes = roster["public_sha256"]
    other = json.loads(read(right, "compare.json", hashes["compare.json"]))
    extra = json.loads(read(right, "supplement.json", hashes["supplement.json"]))
    data = read(right, "dispositions.tsv", hashes["dispositions.tsv"])
    rows = list(csv.DictReader(StringIO(data.decode()), delimiter="\t"))
    keys = [r["case"] for r in rows]
    need(len(keys) == len(set(keys)) == 2658 and other["scheduled"] == cohort(keys)
         and all(r["primary_v3"] in ("0", "1") for r in rows), "invalid W4 roster")
    primary = [r["case"] for r in rows if r["primary_v3"] == "1"]
    need(len(primary) == 1249 and cohort(primary) == other["primary"], "invalid V3 support")
    flags = []
    if not four["clean"]:
        flags.append("W1 audit")
    if other["issues"] or other["timing"] is None:
        flags.append("W4 audit")
    if extra["conflicts"]:
        flags.append("W4 secondary dispute")
    datasets, deployments, stamps, cold, ledgers = set(), {}, [], {}, {}
    for epoch, root, slots in (("W1", left, one["slots"]), ("W4", right, seal["slots"])):
        deployments[epoch] = set()
        for slot in ORDERS[epoch]:
            mode = slot.split("-")[1]
            label = epoch + "/" + slot
            packet = json.loads(gzip.decompress(read(root, slot + ".json.gz", slots[slot]["archive_sha256"])))
            cfg = packet["config"]
            need(cfg["blank_node_check"] == "isolated-v1" and not cfg.get("dispatch_log")
                 and all(cfg[k] == v for k, v in BUDGET.items())
                 and cfg["query_manifest_sha256"] == one["query_manifest_sha256"]
                 and cfg["manifest_sha256"] == one["store_manifest_sha256"], "different schedule, store or limits")
            datasets.add(tuple(cfg[k] for k in GRAPH))
            deployments[epoch].add((cfg["boot_sha256"], cfg["kernel_sha256"]))
            stamps.append(cfg["timestamp"])
            if epoch == "W4":
                identity(slot, cfg, one)
            else:
                need(packet["reference_sha256"] == V3 and packet["source_revision"] == slots[slot]["source_revision"]
                     and cfg["binaries"] == {mode: slots[slot]["worker_sha256"]}, "wrong W1 role")
            ledger = ledgers[label] = schedule(packet["samples"], keys, mode)
            if epoch == "W1":
                need(len(ledger) == len(keys), "W1 schedule changed")
            else:
                need(all(status(ledger.get(r["case"])) == r[slot] for r in rows), "W4 disposition drift")
            cold[label] = packet["summary"]["residency"]["observed_cold"]
            if cold[label] is not True or len(ledger) != len(keys):
                flags.append(label + " residency or incomplete sweep")
    need(len(datasets) == 1 and all(len(d) == 1 for d in deployments.values())
         and stamps == sorted(stamps) and stamps[3] < stamps[4], "different graph, order or within-block boot")
    for epoch, expected in (("W1", four["common_ids_sha256"]), ("W4", other["masks"]["verified_1111"]["ids_sha256"])):
        common = [k for k in keys if all(status(ledgers[epoch+"/"+s].get(k)) == MATCH for s in ORDERS[epoch])]
        need(cohort(common)["ids_sha256"] == expected, "verified cohort drift")
    before, after = [next(iter(deployments[e])) for e in ORDERS]
    metadata = dict(rosters={"W1": W1_PIN, "W4": pin}, orders=ORDERS, reference_sha256=V3,
                    schedule_sha256=one["query_manifest_sha256"], store_manifest_sha256=one["store_manifest_sha256"],
                    P_workers={m: one["slots"]["P-"+m]["worker_sha256"] for m in MODES},
                    P_requested=one["requested"]["P"], X_additions=EXTRA, limits=BUDGET, cold_start=cold,
                    W1_external_collector=one["external_collector_revision"], W4_collector=reg["collector_revision"],
                    same_boot=before[0] == after[0], same_kernel=before[1] == after[1])
    return keys, primary, ledgers, flags, metadata



def stats(series):
    x = sorted(series)
    return dict(n=len(x), sum_ns=sum(x), **{f"p{p}_ns": x[(p*len(x)-1)//100] if x else None for p in (50, 95, 99)})


def change(a, b, ids, clock, repeated=False):
    differences = {k: b[k][clock] - a[k][clock] for k in ids}
    want = dict(cohort=cohort(ids), delta=stats(differences.values()),
                positive=sum(d > 0 for d in differences.values()), ties=sum(d == 0 for d in differences.values()),
                negative=sum(d < 0 for d in differences.values()))
    if repeated:
        want["absolute_drift"] = stats(map(abs, differences.values()))
    else:
        want["over_1_5x"] = [k for k in ids if 2*b[k][clock] > 3*a[k][clock]]
    return want


def envelope(a, b, primary, horizon=HORIZON):
    """Coordinatewise extrema of hypothetical capped wall changes. No latency assigned to failures."""
    def endpoints(row):
        if status(row) == MATCH:
            t = min(horizon, row["wall_ns"])
            return t, t
        return 0, horizon
    low, high = [], []
    for k in primary:
        amin, amax = endpoints(a.get(k))
        bmin, bmax = endpoints(b.get(k))
        low.append(bmin - amax)
        high.append(bmax - amin)
    return dict(horizon_ns=horizon, lower=stats(low), upper=stats(high),
                unknown_pairs=sum(x != y for x, y in zip(low, high, strict=True)))


def disputes(keys, primary, ledgers):
    typed, cardinality, invalid = [], [], []
    for k in keys:
        answers, counts = set(), set()
        for rows in ledgers.values():
            row = rows.get(k)
            label = status(row)
            if label in COMPLETE:
                need((label == "no_reference") == (k not in primary), "inconsistent V3 eligibility")
                answers.add((*row["typed"], row.get("blank_nodes", 0)))
                counts.add(row["typed"][0])
            elif label in ("oversized_rows", "oversized_bytes", "unsupported_bnode"):
                count = row.get("id_rows", row.get("observed_rows"))
                if count is not None:
                    counts.add(count)
            if label in ("mismatch", "invalid_answer", "unattempted") and (not invalid or invalid[-1] != k):
                invalid.append(k)
        if len(answers) > 1:
            typed.append(k)
        if len(counts) > 1:
            cardinality.append(k)
    return dict(typed=typed, cardinality=cardinality, invalid_or_unattempted=invalid)


def mask(states, accepted):
    return "".join("1" if x in accepted else "0" for x in states)


def memberships(cases, eligible):
    """Four bits in logical order A1,P1,P4,X4. The middle two are the repeated control."""
    masks = {k: mask(st, eligible) for k, st in cases.items()}
    by_edge = {}
    for i, edge in enumerate(STEPS):
        both = [k for k, m in masks.items() if m[i:i+2] == "11"]
        by_edge[edge] = dict(both=cohort(both), neither=sum(m[i:i+2] == "00" for m in masks.values()),
                             gained=[k for k, m in masks.items() if m[i:i+2] == "01"],
                             lost=[k for k, m in masks.items() if m[i:i+2] == "10"])
    return dict(patterns=Counter(masks.values()), edges=by_edge,
                four=cohort([k for k, m in masks.items() if m == "1111"]),
                W1_gains_retained_through_X=[k for k, m in masks.items() if m == "0111"],
                W1_gains_absent_in_repeat_P=[k for k, m in masks.items() if m.startswith("010")],
                W4_gains_with_both_P_absent=[k for k, m in masks.items() if m.endswith("001")],
                W4_gains_after_repeat_P_loss=[k for k, m in masks.items() if m.endswith("101")],
                W4_losses_with_both_P_present=[k for k, m in masks.items() if m.endswith("110")],
                W4_losses_after_repeat_P_gain=[k for k, m in masks.items() if m.endswith("010")])


def timing(mode, cases, rows, primary, eight):
    fixed = [k for k, st in cases.items() if st == (MATCH,)*4]
    families = sorted({k.split("/")[0] for k in cases})
    native = mode + "_ns"
    result = {}
    for i, name in enumerate(STEPS):
        a, b = rows[i:i+2]
        matched = [k for k, st in cases.items() if st[i:i+2] == (MATCH, MATCH)]
        repeated = name == "repeat_P"
        for k in matched:
            need(all(type(r[clock]) is int and r[clock] > 0 for r in (a[k], b[k]) for clock in (native, "wall_ns")),
                 "missing verified clock")
        clocks = {field: {group: change(a, b, ids, field, repeated)
                          for group, ids in (("paired", matched), ("same_mode_four", fixed), ("all_eight", eight))}
                  for field in (native, "wall_ns")}
        leave_out = {f: stats(b[k][native] - a[k][native] for k in fixed if k.split("/")[0] != f) for f in families}
        result[name] = dict(clocks=clocks, drop_family_native_four=leave_out)
        if not repeated:
            result[name]["capped_primary_wall"] = envelope(a, b, primary)
    drift = {k: abs(rows[2][k][native] - rows[1][k][native]) for k in fixed}
    result["on_same_mode_four"] = dict(
        ids=cohort(fixed), largest_absolute_P_drift=[
            dict(case=k, delta_ns=rows[2][k][native] - rows[1][k][native])
            for k in sorted(fixed, key=lambda k: (-drift[k], k))[:5]],
        within_absolute_P_drift={STEPS[i]: sum(abs(rows[i+1][k][native] - rows[i][k][native]) <= drift[k]
                                              for k in fixed) for i in (0, 2)})
    return result


def analyze(keys, primary, ledgers, flags, metadata):
    primary_set = set(primary)
    problems = disputes(keys, primary_set, ledgers)
    hold = bool(flags or any(problems.values()))
    states = {m: {k: tuple(status(ledgers[arm+"-"+m].get(k)) for arm in ARMS) for k in keys} for m in MODES}
    eight = [k for k in keys if all(states[m][k] == (MATCH,)*4 for m in MODES)]
    out = dict(schema="wdbench-policy-attribution-v1", metadata=metadata, scheduled=cohort(keys),
               assignments=8*len(keys), primary=cohort(primary), without_reference=len(keys)-len(primary),
               logical_order=list(ARMS), review=hold, audit_flags=flags, conflicts=problems, shared_eight=cohort(eight),
               outcomes={name: Counter(status(run.get(k)) for k in keys) for name, run in ledgers.items()}, modes={})
    for mode, cases in states.items():
        transitions = {edge: Counter(s[i]+"->"+s[i+1] for s in cases.values()) for i, edge in enumerate(STEPS)}
        rows = [ledgers[arm+"-"+mode] for arm in ARMS]
        out["modes"][mode] = dict(
            transitions=transitions, verified=memberships(cases, {MATCH}), typed=memberships(cases, COMPLETE),
            timing=None if hold else timing(mode, cases, rows, primary, eight))
    cols = ["case", "primary_v3"]
    for m in MODES:
        cols += [x+"-"+m for x in ARMS] + [m+"_verified", m+"_complete"]
    lines = ["\t".join(cols)]
    for k in keys:
        fields = [k, str(int(k in primary_set))]
        for m in MODES:
            st = states[m][k]
            fields.extend([*st, mask(st, {MATCH}), mask(st, COMPLETE)])
        lines.append("\t".join(fields))
    tsv = ("\n".join(lines) + "\n").encode()
    out["membership_sha256"] = digest(tsv)
    return out, tsv



def table(lines, labels, data):
    for row in (labels, ["---"]*len(labels), *data):
        need(len(row) == len(labels), "table layout")
        lines.append("| " + " | ".join("—" if x is None else str(x) for x in row) + " |")
    lines.append("")


def review(doc):
    meta = doc["metadata"]
    lines = ["# WDBench policy changes and the repeated P control", "",
             f"Each of eight runs scheduled {doc['scheduled']['n']:,} IDs, including "
             f"{doc['primary']['n']:,} with isolated V3 references. All eight runs shared "
             f"{doc['shared_eight']['n']:,} verified IDs. Typed completions also count ungraded or mismatched bags. "
             "Memory and output refusals remain separate from missing attempts.", "",
             "W1 compares stock A against P, changing both worker revision and requested controls. "
             "W4 compares P against X on the P worker. X adds support and bridge bits, component closure, "
             "bound selection, both path factors and the star guard. The same P worker binary and requested "
             "controls recur for each interface. The collectors differ and the timings contain no proof traces.",
             "", "Collection order was A IDs, P IDs, P HTTP, A HTTP in W1 and P IDs, X IDs, X HTTP, P HTTP in W4. "
             f"Boot match = {meta['same_boot']}. Kernel match = {meta['same_kernel']}. "
             "Sweep-start residency does not determine query-level cache state. "
             "The repeated P difference includes order, time and collector effects. "
             "It cannot identify a correction to subtract from either policy comparison.", ""]
    if doc["review"]:
        lines += ["**Hold for review.** Audit flags or disputed results suppress every clock table. "
                  "The JSON lists the affected IDs and flags.", ""]
    lines += ["## Coverage changes", "",
              "The repeated P row compares its W1 and W4 outcomes. Gains and losses are directional. "
              "The four count columns partition every scheduled ID.", ""]
    changes, attribution, stats_table, envelopes, drift_table = [], [], [], [], []
    names = {"W1": "W1 A → P", "repeat_P": "Repeated P", "W4": "W4 P → X"}
    for mode, data in doc["modes"].items():
        m = "IDs" if mode == "ids" else "HTTP"
        for kind in ("verified", "typed"):
            for edge in STEPS:
                e = data[kind]["edges"][edge]
                changes.append([m, names[edge], kind, e["both"]["n"], len(e["gained"]), len(e["lost"]), e["neither"]])
        g = data["verified"]
        attribution.append([m, len(g["W1_gains_retained_through_X"]), len(g["W1_gains_absent_in_repeat_P"]),
                            len(g["W4_gains_with_both_P_absent"]), len(g["W4_gains_after_repeat_P_loss"]),
                            len(g["W4_losses_with_both_P_present"]), len(g["W4_losses_after_repeat_P_gain"])])
        if not data["timing"]:
            continue
        observed = data["timing"]["on_same_mode_four"]
        for edge in STEPS:
            record = data["timing"][edge]
            view = record["clocks"][mode+"_ns"]["same_mode_four"]
            q = view["delta"]
            stats_table.append([m, names[edge], q["n"], q["p50_ns"], q["p95_ns"], q["p99_ns"],
                                view["negative"], view["ties"], view["positive"]])
            if edge == "repeat_P":
                continue
            omitted = [s["p50_ns"] for s in record["drop_family_native_four"].values() if s["n"]]
            drift_table.append([m, names[edge], q["n"], observed["within_absolute_P_drift"][edge],
                                min(omitted, default=None), max(omitted, default=None)])
            env = record["capped_primary_wall"]
            envelopes.append([m, names[edge], env["lower"]["n"], env["unknown_pairs"],
                              env["lower"]["p50_ns"], env["upper"]["p50_ns"],
                              env["lower"]["p99_ns"], env["upper"]["p99_ns"]])
    table(lines, ["Interface", "Comparison", "Criterion", "Both", "Gained", "Lost", "Neither"], changes)
    lines += ["The first two W1 columns describe selected subsets of the W1 gains. "
              "The four W4 columns split all verified gains and losses according to the repeated P status. "
              "A P miss means absence of a verified match. The underlying reason can differ between runs.", ""]
    table(lines, ["Interface", "W1 gains kept by P and X", "W1 gains absent on repeat P",
                  "W4 gains after two P misses", "W4 gains after P lost match",
                  "W4 losses after two P matches", "W4 losses after P gained match"], attribution)
    if not doc["review"]:
        lines += ["## Paired changes on identical IDs", "",
                  "For each interface, all three rows use only the IDs verified in all four corresponding runs. "
                  "The native clock ends before serialization for IDs and includes transfer for HTTP. "
                  "Signed nanoseconds are P minus A within W1, later P minus earlier P for repeat drift, "
                  "and X minus P within W4. Each quantile ranks the individual differences. "
                  "Positive values mean longer elapsed time.", ""]
        table(lines, ["Interface", "Comparison", "N", "p50", "p95", "p99", "Negative", "Tied", "Positive"],
              stats_table)
        lines += ["## Sensitivity to repeated observations and missing answers", "",
                  "The fourth column counts cases where the absolute policy difference is at most the absolute "
                  "change between P runs on the same ID. This is a descriptive comparison of magnitudes. "
                  "The last columns give the range of median paired native changes in ns after dropping each "
                  "query family in turn. Each query has one observation per slot. These ranges describe "
                  "workload composition and carry no run-to-run confidence level.", ""]
        table(lines, ["Interface", "Comparison", "N", "Within P drift", "Min omitted-family p50",
                      "Max omitted-family p50"], drift_table)
        lines += ["For the next table cap request wall time at 62 seconds. Keep observed verified clocks up "
                  "to the cap and allow any missing verified clock to range from zero to that cap. "
                  "The resulting bounds describe hypothetical capped differences across the primary cohort. "
                  "They cannot recover unfinished runtimes or grade a failed answer.", ""]
        table(lines, ["Interface", "Comparison", "V3 N", "Incomplete pairs", "p50 low (ns)", "p50 high (ns)",
                      "p99 low (ns)", "p99 high (ns)"], envelopes)
    lines += ["[Per-ID dispositions](membership.tsv) and [the full reduction](comparison.json) retain all "
              "assignment groups and changes. The two policy contrasts have different controls. "
              "No cross-campaign speedup or isolated effect of an individual option follows.", ""]
    return "\n".join(lines).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("w1", type=Path)
    parser.add_argument("w4", type=Path)
    parser.add_argument("--w4-pin", required=True, help="trusted public full roster SHA-256")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--output", type=Path)
    actions.add_argument("--check", type=Path)
    args = parser.parse_args()
    doc, rows = analyze(*inputs(args.w1, args.w4, args.w4_pin))
    files = {"comparison.json": encode(doc), "membership.tsv": rows, "review.md": review(doc)}
    dest = args.output or args.check
    need(all(not dest.resolve().is_relative_to(root.resolve()) for root in (args.w1, args.w4)),
         "separate report directory required")
    if args.output:
        dest.mkdir(mode=0o700)
        for name, data in files.items():
            with (dest/name).open("xb") as output:
                output.write(data)
    else:
        need({p.name for p in dest.iterdir()} == set(files), "comparison inventory changed")
        for name, data in files.items():
            read(dest, name, digest(data))
    print(json.dumps(dict(review=doc["review"], sha256={k: digest(v) for k, v in files.items()}), sort_keys=True))
    return int(doc["review"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, OSError, ValueError, TypeError, EOFError, IndexError) as err:
        print("Comparison rejected —", str(err) if type(err) is ValueError else type(err).__name__, file=sys.stderr)
        sys.exit(2)
