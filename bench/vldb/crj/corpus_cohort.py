#!/usr/bin/env python3
"""Reconcile observed eligibility, actual counters, a separate prefix oracle and paired WDBench starts."""
import argparse
from collections import Counter, defaultdict
import gzip
from pathlib import Path
from statistics import geometric_mean, median
import sys

import corpus
import corpus_cohort_pack as panel
from corpus_pack import LINKS, LINKS_HASH, POLICIES, RESULTS, digest, encoded, parse, pinned, require

PREFIXES = RESULTS / "crj-prefixes/report.json"
PREFIXES_HASH = "e2a890354bd1ec404516e60f67ea3908decc75dcf91c8ac59a4d070c4012b161"
SHAPE = ("rows", "sources", "targets", "pairs", "plus", "inverse", "predicate_known", "eligible", "reason")
COUNTERS = ("events", "edges", "rounds", "seeks", "counts")
COSTS = ("scheduler_ns", "probe_ns")


def summarize_work(arm, rows, observation, oracle):
    selected, extras, changed, fallbacks = {}, [], [], []
    for r in rows:
        key = r["id"]
        batches = r["batches"]
        if arm in POLICIES:
            def project(records):
                return [tuple(b[k] for k in SHAPE) for b in records]
            if project(batches) != project(observation[key]):
                changed.append(key)
        for b in batches:
            if b["fallback"]:
                fallbacks.append(key)
            if b["eligible"]:
                if key in selected:
                    extras.append(key)
                selected[key] = b
    work = [b for r in rows for b in r["batches"] if b["eligible"]]
    total = {field: sum(b[field] for b in work) for field in (*COUNTERS, *COSTS, "rows", "pairs")}
    out = dict(batches=len(work), changed_shapes=changed, multiple=extras, fallback=fallbacks,
               peak_bytes=max((b["peak_bytes"] for b in work), default=0),
               by_query={k: {n: b[n] for n in (*COUNTERS, *COSTS)} for k, b in selected.items()}, **total)
    if arm in oracle:
        proof = oracle[arm]
        matched = [k for k, b in selected.items() if k in proof["by_query"]
                   and b["events"] == proof["by_query"][k]["events"]]
        exact = (not changed and not extras and not fallbacks and len(matched) == len(selected) == proof["queries"]
                 and out["rows"] == proof["original_demands"] and out["pairs"] == proof["distinct_pairs"])
        out["oracle"] = dict(matched=matched, total_opt=proof["opt"] if exact else None,
                             aggregate_ratio=proof["ratio"] if exact else None, complete=exact)
    return out


def by_block(rows, mode, common):
    values = defaultdict(list)
    for row in rows:
        if row["id"] in common and row["repeat"] >= 0:
            require(row["status"] == "ok", "partial result in paired clock")
            values[row["block"], row["id"]].append(row[mode + "_ns"])
    return {key: median(ns) for key, ns in values.items()}


def timed(arms, mode, keys, control="main"):
    common = [k for k in keys if all(r["status"] == "ok" for rows in arms.values() for r in rows if r["id"] == k)]
    medians = {a: by_block(rows, mode, common) for a, rows in arms.items()}
    blocks = sorted({r["block"] for r in arms[control]})
    result = {}
    for a, rows in arms.items():
        samples = [r for r in rows if r["id"] in common and r["repeat"] >= 0]
        paired = {}
        block_gm = []
        if common:
            for block in blocks:
                ratios = [medians[control][block, k] / medians[a][block, k] for k in common]
                block_gm.append(round(geometric_mean(ratios), 8))
            for k in common:
                ns = [medians[a][i, k] for i in blocks]
                main = [medians[control][i, k] for i in blocks]
                paired[k] = dict(block_medians_ns=ns, delta_ns=median(ns) - median(main))
        elapsed = sum(r["wall_ns"] for r in samples)
        result[a] = dict(typed_clock=corpus.distribution(r[mode + "_ns"] for r in samples),
                         typed_exchange_per_s=round(len(samples) * 1e9 / elapsed, 6) if elapsed else None,
                         paired_geometric_mean_by_block=block_gm, paired=paired,
                         wins=[k for k, v in paired.items() if v["delta_ns"] < 0],
                         losses=[k for k, v in paired.items() if v["delta_ns"] > 0])
    return dict(common=common, excluded=[k for k in keys if k not in common], arms=result)


def evaluate(run, observer, refs, oracle, issues, answers, sizes, validated=None):
    tag = run["tag"]
    phase, mode = (panel.v2.TAGS if tag in panel.v2.TAGS else panel.TAGS)[tag]
    m, groups, segments = validated or panel.validate(run, tag, observer)
    out = {}
    for arm, rows in groups.items():
        label = f"{tag}/{arm}"
        typed, count_only = 0, 0
        failed = defaultdict(Counter)
        for row in rows:
            k = row["id"]
            status = row["status"]
            if status != "ok":
                failed[k][status] += 1
            full = row.get("typed")
            n = full[0] if full else row.get("id_rows", row.get("observed_rows"))
            if full:
                if answers.setdefault(k, full) != full:
                    issues["typed"].append(f"{label}/{k}")
                typed += int(k in refs and full == refs[k])
            if n is not None:
                if sizes.setdefault(k, n) != n:
                    issues["row_count"].append(f"{label}/{k}")
                count_only += int(not full and k in refs and n == refs[k][0])
        leaves = segments[arm]
        stats = dict(attempts=len(rows), statuses=Counter(r["status"] for r in rows), failures=failed,
                     hdt_matches=typed, hdt_count_only=count_only,
                     process_hwm_bytes=max((r.get("hwm_bytes", 0) for r in rows), default=0),
                     peak_cgroup_bytes=max(leaf["peak_bytes"] for leaf in leaves),
                     starts=len(leaves), oom_kills=sum(leaf["oom_kill"] for leaf in leaves))
        if m["diagnostics"]:
            work = summarize_work(arm, rows, observer["observations"], oracle)
            stats["work"] = work
            if work["changed_shapes"] or ("oracle" in work and not work["oracle"]["complete"]):
                issues["dispatch"].append(label)
        out[arm] = stats
    seconds = run["utc_seconds"]["complete"] - run["utc_seconds"]["started"]
    attempts = sum(x["attempts"] for x in out.values())
    complete = sum(x["statuses"]["ok"] for x in out.values())
    summary = dict(arms=out, utc_seconds=run["utc_seconds"], attempts=attempts, elapsed_s=seconds,
                   submitted_per_s=round(attempts / seconds, 6), typed_per_s=round(complete / seconds, 6),
                   source=panel.SOURCES[tag.split("-")[2]])
    if m["diagnostics"]:
        # Hold the independently answered subset fixed across all policies.
        common = [k for k in m["query_sha256"] if k in refs and
                  all(r["status"] == "ok" for rows in groups.values() for r in rows if r["id"] == k)]
        summary["common_links"] = common
        for arm, stats in out.items():
            work = [b for r in groups[arm] if r["id"] in common for b in r["batches"] if b["eligible"]]
            stats["common_work"] = {k: sum(b[k] for b in work) for k in (*COUNTERS, *COSTS)}
    if phase == "timing":
        summary["timing"] = timed(groups, mode, list(m["query_sha256"]))
    return summary


def synchronized(campaigns):
    """An equal work count says nothing about nanosecond equality."""
    differences = []
    for phase in ("audit", "answers"):
        pair = [t for t in campaigns if t.startswith(phase + "-")]
        if len(pair) < 2:
            continue
        for a in campaigns[pair[0]]["arms"]:
            def counters(tag):
                records = campaigns[tag]["arms"][a]["work"]["by_query"]
                return {k: [v[f] for f in COUNTERS] for k, v in records.items()}
            if counters(pair[0]) != counters(pair[1]):
                differences.append(f"{phase}/{a}")
    return differences


def report(folder):
    runs, receipts = corpus.load(folder)
    corpus.schedule(runs)
    observer = runs[corpus.OBSERVER]
    refs = pinned(LINKS, LINKS_HASH)["answers"]
    oracle = pinned(PREFIXES, PREFIXES_HASH)["policies"]
    answers = refs.copy()
    sizes = {k: v[0] for k, v in refs.items()}
    for m in ("ids", "http"):
        baseline = runs[corpus.BASE.format(m)]["evidence"]["modes"][m]["outcomes"]
        for k, v in baseline.items():
            if isinstance(v, list):
                require(answers.setdefault(k, v) == v and sizes.setdefault(k, v[0]) == v[0], "control mismatch")
    issues = defaultdict(list)
    hashes, campaigns, boots = {}, {}, set()
    windows = [r["utc_seconds"] for r in runs.values()]
    for path in sorted((folder / "cohorts").glob("*.json.gz")):
        tag = path.name.removesuffix(".json.gz")
        raw = gzip.decompress(path.read_bytes())
        run = parse(raw)
        require(tag in panel.TAGS and run["tag"] == tag and raw == encoded(run), "subgroup file")
        require(run["utc_seconds"]["started"] >= observer["utc_seconds"]["complete"], "late selection")
        hashes[tag] = digest(raw)
        boots.add(run["trial_boot_sha256"])
        windows.append(run["utc_seconds"])
        campaigns[tag] = evaluate(run, observer, refs, oracle, issues, answers, sizes)
    require(len(boots) == 1, "missing trials or different boots")
    ordered = sorted(campaigns, key=lambda tag: campaigns[tag]["utc_seconds"]["started"])
    require(ordered == [tag for tag in panel.TAGS if tag in campaigns], "wrong subgroup phase order")
    windows.sort(key=lambda t: t["started"])
    require(all(a["complete"] <= b["started"] for a, b in zip(windows, windows[1:])), "overlapping jobs")
    drift = synchronized(campaigns)
    if drift:
        issues["cross_interface_counters"] = drift
    controls = {k: receipts[k] for k in (corpus.OBSERVER, corpus.BASE.format("ids"), corpus.BASE.format("http"))}
    return dict(format="crj-cohort-report-v1", packs_sha256=hashes, controls_sha256=controls,
                reference_sha256=LINKS_HASH, prefixes_sha256=PREFIXES_HASH,
                campaigns=campaigns, issues=issues, pending=sorted(panel.TAGS.keys() - campaigns.keys()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--complete", action="store_true")
    args = parser.parse_args()
    result = report(args.folder)
    if args.verify:
        require(args.verify.read_bytes() == encoded(result), "subgroup report drift")
    else:
        sys.stdout.buffer.write(encoded(result))
    if result["issues"]:
        raise SystemExit("subgroup validation failed, see issues")
    if args.complete and result["pending"]:
        raise SystemExit("subgroups incomplete, see pending")


if __name__ == "__main__":
    main()
