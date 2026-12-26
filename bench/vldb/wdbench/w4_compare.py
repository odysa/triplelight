"""Reduce W4 without changing W1 rosters, treatments or reference labels."""

from collections import Counter, defaultdict
from itertools import combinations

from bench.vldb.wdbench import gap_compare, gap_four, gap_provenance, gap_regrade, gap_shapes, gap_supplement
from bench.vldb.wdbench import paired_metrics as metrics
from audit_pack import encoded, ordered, require, same
from paired_runs import Run
from prepare import FILES, digest
from run import ISOLATED_BNODES

ORDER = ("P-ids", "X-ids", "X-http", "P-http")
MODES = ("ids", "http")
MATCH = "verified_match"
COMPLETE = {MATCH, "no_reference", "mismatch"}
TRANSLATE = {"match": MATCH, "unverified": "no_reference"}


def denominator(keys):
    keys = list(keys)
    return dict(n=len(keys), ids_sha256=digest(encoded(keys)))


def distribution(values):
    """Independent nearest ranks for comparison to the private reducer."""
    ordered_values = sorted(values)
    n = len(ordered_values)
    ranks = {f"p{p}": ordered_values[(n * p + 99) // 100 - 1] if n else None for p in (50, 95, 99)}
    return dict(n=n, total=sum(ordered_values), **ranks)


def bag(row):
    count, fingerprint = row["typed"]
    return count, fingerprint, row.get("blank_nodes", 0)


def schedule(suite):
    # Independent rank calculation. The first six *within each family* form the gate.
    def rank(key):
        return digest(key.encode("ascii"))

    ids = []
    for family, (size, _) in FILES.items():
        group = sorted((f"{family}/{i}" for i in range(1, size + 1)), key=rank)
        ids.extend(group[:6] if suite == "gate" else group)
    keys = sorted(ids, key=rank)
    require(len(keys) == {"full": 2658, "gate": 30}[suite] and [case.key for case in ordered(suite)] == keys,
            "schedule denominator")
    return keys


def primary(row, expected):
    if not row:
        return "unattempted"
    if row["status"] != "ok":
        return row["status"]
    if expected is None:
        return "no_reference"
    return MATCH if row["typed"] == expected else "mismatch"


def slot_rows(pack, keys, reference):
    samples = pack["samples"]
    require([r["case"] for r in samples] == keys[:len(samples)], "assignment mismatch")
    rows = dict.fromkeys(keys)
    rows.update((r["case"], r) for r in samples)
    labels = {k: primary(r, reference.get(k)) for k, r in rows.items()}
    require(all(metrics.outcome(rows[k]) == labels[k] for k in keys), "typed reference disagreement")
    run = Run(pack["summary"]["mode"], pack["config"], {}, rows, pack["workers"] or [], None)
    clocks = metrics.summary(run, keys)
    counts = Counter(labels.values())
    scores = pack["summary"]["scores"]
    failures = {k: n for k, n in counts.items() if k not in COMPLETE | {"invalid_answer", "unattempted"}}
    require(same(counts, clocks["outcomes"]) and counts[MATCH] == scores["typed_match"]
            and counts["no_reference"] == scores["typed_unverified"] and counts["mismatch"] == scores["typed_wrong"]
            and counts["invalid_answer"] == scores["invalid_answer"] and scores["missing"] == counts["unattempted"]
            and scores["assigned"] == len(keys) and scores["attempted"] == len(samples)
            and scores["reference_cases"] == len(reference.keys() & rows.keys()) and scores["incomplete"] == failures,
            "different single-slot outcomes")
    typed = {k: bag(r) for k, r in rows.items() if labels[k] in COMPLETE}
    require(same(distribution(r["wall_ns"] for r in samples), clocks["all_attempt_wall_ns"]),
            "all-attempt clock discrepancy")
    for group, selected in (("verified", {MATCH}), ("typed", COMPLETE)):
        values = [r[run.mode + "_ns"] for k, r in rows.items() if labels[k] in selected]
        require(same(distribution(values), clocks[group]["clock_ns"]), "completed clock discrepancy")
    summary = dict(
        audit=scores, issues=pack["summary"]["issues"], timing=clocks, memory=metrics.memory(run),
        residency=pack["summary"]["residency"], answer_sha256=digest(encoded(typed)),
        attempted=denominator(r["case"] for r in samples), complete=denominator(typed),
        by_outcome={name: denominator(k for k in keys if labels[k] == name) for name in sorted(counts)},
        by_reference={key: Counter(labels[k] for k in keys if (k in reference) == eligible)
                      for key, eligible in (("primary_v3", True), ("no_primary", False))},
    )
    return rows, labels, summary


def pairs(rows, labels, keys):
    """All six comparisons use W1 typed identity, including unverified bags and blank counts."""
    ledgers = {s: {k: r or {"status": "unattempted"} for k, r in rows[s].items()} for s in ORDER}
    result = {}
    for left, right in combinations(ORDER, 2):
        if left.startswith("X") and right.startswith("P"):
            left, right = right, left
        a, b = labels[left], labels[right]
        comparison = gap_compare.pair(ledgers[left], ledgers[right])
        grouped = defaultdict(list)
        for k in keys:
            grouped[a[k] + "->" + b[k]].append(k)
        transitions = {"->".join(TRANSLATE.get(s, s) for s in name.split("->")): n
                       for name, n in comparison["transitions"].items()}
        require({k: len(ids) for k, ids in grouped.items()} == transitions, "different pair transitions")
        for field, states in (("matches", {MATCH}), ("completion", COMPLETE)):
            for change, x, y in (("gained", a, b), ("lost", b, a)):
                selected = [k for k in keys if x[k] not in states and y[k] in states]
                require(selected == comparison[change + "_" + field], "different pair gains or losses")
        result[left + "/" + right] = dict(comparison, transitions=transitions,
                                           transition_ids={k: denominator(ids) for k, ids in grouped.items()})
    return result


def contrast(rows, mode, keys, clock):
    field = mode + "_ns" if clock == "native" else "wall_ns"
    p, x = [[rows[f"{arm}-{mode}"][k][field] for k in keys] for arm in ("P", "X")]
    delta = [b - a for a, b in zip(p, x, strict=True)]
    return dict(clock=field, support=denominator(keys), P=distribution(p), X=distribution(x),
                X_minus_P=distribution(delta), faster=sum(d < 0 for d in delta),
                slower=sum(d > 0 for d in delta), ties=delta.count(0),
                over_1_5x=[k for k, a, b in zip(keys, p, x, strict=True) if 2 * b > 3 * a])


def timing(rows, labels, keys, common):
    result = {}
    for mode in MODES:
        support = [k for k in keys if labels["P-" + mode][k] == labels["X-" + mode][k] == MATCH]
        result[mode] = dict(paired_native_ns=contrast(rows, mode, support, "native"),
                            paired_wall_ns=contrast(rows, mode, support, "wall"),
                            common_four_native_ns=contrast(rows, mode, common, "native"))
    return result


def shapes(keys, labels, pairings, changed):
    catalog, paths = gap_shapes.inventory()
    selected = {k: catalog[k] for k in keys}
    sites = defaultdict(list, {k: paths[k] for k in keys if k in paths})
    changes = {}
    for mode in MODES:
        pair = pairings[f"P-{mode}/X-{mode}"]
        changes[mode] = [set(pair[k]) for k in gap_shapes.CHANGES]
    tables = gap_shapes.tables(selected, sites, labels, changes)
    require(tables["all"]["cases"] == sum(r["cases"] for r in tables["families"].values()) == len(keys),
            "shape denominator")
    require(all([Counter(labels[s].values())[k] for s in ORDER] == vector
                for k, vector in tables["all"]["statuses"].items()), "shape marginals")
    return dict(order=list(ORDER), change_order=list(gap_shapes.CHANGES), tables=tables,
                changes_or_conflicts={k: selected[k] for k in keys if k in changed},
                labels_sha256=dict(static=gap_shapes.STATIC, intents=gap_shapes.paired_cases.INTENTS,
                                   sites=gap_shapes.wd_funnel.SITES_SHA,
                                   **{p: gap_shapes.paired_cases.PINS[p] for p in gap_shapes.PANELS}))


def supplement(rows, keys):
    """An auxiliary HDT comparison must never edit a primary status or timing set."""
    groups = gap_supplement.load()
    results, conflicts = {}, []
    for slot in ORDER:
        arm = rows[slot]
        results[slot] = {}
        for name, targets in groups.items():
            selected = [k for k in keys if k in targets]
            available = {k: targets[k] for k in selected if arm[k]}
            joined = gap_regrade.join(arm, available)
            if joined["disagreements"] or joined["count_disputes"]:
                conflicts.append(slot + "." + name)
            results[slot][name] = dict(schedule=denominator(selected), unattempted=[k for k in selected if not arm[k]],
                                       attempted=joined)
    return dict(posthoc_sha256=gap_supplement.PIN, oversized_oracle=gap_supplement.REFUSAL,
                conflicts=conflicts, results=results)


def compare(packs, suite):
    keys = schedule(suite)
    bags, _, _ = gap_provenance.reference_data(ISOLATED_BNODES, gap_compare.V3)
    require(len(bags) == 1249 and set(bags) <= set(schedule("full")), "wrong V3 cohort")
    rows, labels, runs, issues = {}, {}, {}, []
    for slot in ORDER:
        item = packs[slot]
        rows[slot], labels[slot], runs[slot] = slot_rows(item, keys, bags)
        run = runs[slot]
        issues.extend(slot + "." + issue for issue in run["issues"])
        if not run["residency"]["requested_cold"]:
            issues.append(slot + ".no_eviction")
        if run["residency"]["observed_cold"] is not True and "residual_pages" not in run["issues"]:
            issues.append(slot + ".not_cold")
    contrasts = pairs(rows, labels, keys)
    masks, disagreement = defaultdict(list), set()
    lines = ["\t".join(["case", "primary_v3", *ORDER, "complete_mask", "verified_mask", "typed_conflict"])]
    for k in keys:
        status = [labels[s][k] for s in ORDER]
        complete = "".join("1" if v in COMPLETE else "0" for v in status)
        verified = "".join("1" if v == MATCH else "0" for v in status)
        masks["complete_" + complete].append(k)
        masks["verified_" + verified].append(k)
        if len({bag(rows[s][k]) for s in ORDER if labels[s][k] in COMPLETE}) > 1:
            disagreement.add(k)
        lines.append("\t".join([k, str(int(k in bags)), *status, complete, verified, str(int(k in disagreement))]))
    require(disagreement == {k for p in contrasts.values() for k in p["different_answers"]}, "conflict mismatch")
    disputes = {k for p in contrasts.values() for k in p["count_disputes"]}
    if disagreement:
        issues.append("typed_conflicts")
    if disputes:
        issues.append("count_disputes")
    common = masks["verified_1111"]
    require(disagreement.isdisjoint(common), "conflicting verified fingerprints")
    shared = set(common)
    for slot, run in runs.items():
        run["dispositions"] = gap_four.denominator(run["timing"], len(common))
        outside = denominator(k for k in keys if labels[slot][k] == MATCH and k not in shared)
        require(outside["n"] == run["dispositions"]["verified_outside_common"], "dropped match")
        run["verified_outside_common"] = outside
    changed = disputes | disagreement | {k for mode in MODES for field in gap_shapes.CHANGES
                                        for k in contrasts[f"P-{mode}/X-{mode}"][field]}
    posthoc = supplement(rows, keys)
    report = dict(format="wdbench-w4-star-v1", suite=suite, order=list(ORDER), issues=issues,
                  scheduled=denominator(keys), assignments=4 * len(keys), reference_sha256=gap_compare.V3,
                  primary=denominator(k for k in keys if k in bags), no_primary=denominator(k for k in keys if k not in bags),
                  store=packs[ORDER[0]]["config"]["manifest_sha256"],
                  runs=runs, pairs=contrasts, masks={k: denominator(v) for k, v in masks.items()},
                  typed_conflicts=sorted(disagreement), count_conflicts=sorted(disputes),
                  timing=timing(rows, labels, keys, common) if not issues else None)
    files = {"compare.json": report, "dispositions.tsv": ("\n".join(lines) + "\n").encode(),
             "shapes.json": shapes(keys, labels, contrasts, changed), "supplement.json": posthoc}
    return files, not issues and not posthoc["conflicts"]


def reconcile(signed, public, campaign):
    """Fail staging if independently reduced claims disagree with the sealed private reviewer."""
    require(same(signed["slots"], campaign["slots"]) and same(signed["registration"], campaign["registration"]),
            "different private assignments")
    common = public["masks"]["verified_1111"]
    require(signed["selected_per_slot"] == public["scheduled"]["n"]
            and signed["assignments"] == public["assignments"]
            and signed["case_order_sha256"] == public["scheduled"]["ids_sha256"]
            and signed["common_verified"] == common["n"] and signed["common_ids_sha256"] == common["ids_sha256"]
            and sorted(signed["typed_conflicts"]) == public["typed_conflicts"]
            and signed["comparative_timing"] == (not signed["issues"]), "private support mismatch")
    require(signed["comparative_timing"] or public["timing"] is None, "unreviewed timing")
    for slot in ORDER:
        before, after = signed["runs"][slot], public["runs"][slot]
        for field in ("audit", "timing", "memory", "residency"):
            require(same(before[field], after[field]), "private run mismatch")
        for key, suffix in (("receipt", ".json"), ("coverage", ".json"),
                            ("samples", ".jsonl"), ("cgroups", ".jsonl")):
            files = campaign["slots"][slot]["files"]
            require(before[key + "_sha256"] == files.get(f"{slot}/{key}{suffix}"), "private input mismatch")
    for mode in MODES:
        before = signed["modes"][mode]
        after = public["pairs"][f"P-{mode}/X-{mode}"]
        transitions = {a + "->" + b: n for a, group in before["transitions"].items() for b, n in group.items()}
        require(transitions == after["transitions"] and before["unequal_typed_ids"] == after["different_answers"]
                and all(before["matches"][change + "_ids"] == after[change + "_matches"]
                        for change in ("gained", "lost")), "private pair mismatch")
        if public["timing"] is None:
            continue
        clocks = public["timing"][mode]
        require(before["verified_ids_sha256"] == clocks["paired_native_ns"]["support"]["ids_sha256"]
                and before["native_tail"]["x_over_1_5x"] == clocks["paired_native_ns"]["over_1_5x"],
                "private paired support or tail mismatch")
        for key, clock in clocks.items():
            require(all(same(before[key][f], clock[f]) for f in ("P", "X", "X_minus_P", "faster", "slower", "ties")),
                    "private paired clock mismatch")
