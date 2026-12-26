"""Replay answers and optional paired clocks from four isolated-V3 gap_pack archives."""

import argparse
from collections import Counter
import csv
from datetime import datetime
import gzip
import io
import json
from itertools import combinations
from pathlib import Path
import sys

from . import gap_cache, gap_pack, gap_provenance, gap_bindings, gap_isolated, paired_cases, paired_metrics
from audit_pack import encoded, ordered, parse, require, same
from paired_runs import Run, check_attempt, strategy
from prepare import digest
import run


ORDER = ("A-ids", "P-ids", "P-http", "A-http")
REVISIONS = {"A": "e7110ab72614d89283e0318f4a3519232be670b6", "P": "83eafe4243f60b9a3620b5d4ee3261bd68a6db89"}
POLICIES = {"physical", "crj_anchor", "crj", *gap_provenance.OPTIONS}
V3 = gap_isolated.EXPORT_SHA
TREATMENT = dict(physical=dict(chain="paid-pivots", product="anchors", sip="auto"),
                 crj_anchor="frontier", crj="meeting")


def load(path):
    raw = path.read_bytes()
    # gap_pack owns all frame, reference, provenance and cgroup validation.
    summary = gap_pack.check(raw)
    require(not {"coverage", "dispatch", "cgroups"}.intersection(summary["issues"]), "incomplete run evidence")
    pack = parse(gzip.decompress(raw))
    pack["archive_sha256"] = digest(raw)
    return pack


def bind(packs, keys):
    """Pin the four slots and compare common controls independently of the A/P treatment."""
    require(tuple(packs) == ORDER, "expected A-ids, P-ids, P-http, A-http")
    common, previous = None, None
    arms, workers = {}, {}
    for name, pack in packs.items():
        arm, mode = name.split("-")
        config, proof = pack["config"], pack["provenance"]
        require(pack["source_revision"] == REVISIONS[arm] and list(config["binaries"]) == [mode],
                "worker revision or interface in wrong slot")
        require(pack["reference_sha256"] == V3 and config.get("blank_node_check") == run.ISOLATED_BNODES,
                "isolated V3 reference required")
        require(not config.get("dispatch_log"), "diagnostics cannot occupy a full-run slot")
        require([r["case"] for r in pack["samples"]] == keys, "missing full assignments")
        stamp = datetime.strptime(config["timestamp"], "%Y-%m-%dT%H:%M:%SZ")
        require(previous is None or previous < stamp, "different collection order")
        previous = stamp
        policy = {k: v for k, v in config.items() if k in POLICIES and v is not None}
        require(arm != "A" or not policy, "A must use stock controls")
        require(same(arms.setdefault(arm, policy), policy), "inconsistent cohort controls")
        fingerprints = {m: proof["binaries"][binary] for m, binary in gap_provenance.WORKERS.items()}
        require(same(workers.setdefault(arm, fingerprints), fingerprints), "inconsistent cohort worker digests")
        settings = {k: v for k, v in config.items()
                    if k not in POLICIES | {"binaries", "timestamp", "dispatch_log"}}
        for key in ("timeout_s", "grace_s"):
            settings[key] = float(settings[key])
        binding = dict(settings=settings, store=proof["store"], importer_revision=proof["importer_revision"],
                       importer_sha256=proof["binaries"]["triplelight-import-hdt"])
        common = common or binding
        require(same(common, binding), "different boot, graph, importer, store, or controls")
    require(len({v for cohort in workers.values() for v in cohort.values()}) == 4, "reused worker binary")
    return dict(common, revisions=REVISIONS, workers=workers, requested=arms)


def references(keys):
    ordinary, _ = gap_provenance.frozen(None, gap_bindings.EXPORTS[None])
    isolated, _ = gap_provenance.frozen(run.ISOLATED_BNODES, gap_isolated.BASE)
    current, _ = gap_provenance.frozen(run.ISOLATED_BNODES, V3)
    legacy = isolated.keys() - ordinary.keys()
    extra = current.keys() - isolated.keys()
    require(legacy == {gap_provenance.rescore_full.BLANK}
            and (len(ordinary), len(extra), len(current)) == (1223, 25, 1249)
            and current.keys() <= set(keys)
            and all(isolated.get(k) == v for k, v in ordinary.items())
            and all(current.get(k) == v for k, v in isolated.items()), "different reference cohorts")
    prior = Path(__file__).resolve().parents[3] / "docs/vldb/wd-funnel/intents.tsv"
    raw = prior.read_bytes()
    require(digest(raw) == paired_cases.INTENTS, "changed historical census")
    rows = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
    require([r["case"] for r in rows] == keys, "different historical assignments")
    previous = {r["case"] for r in rows if "verified_match" in list(r.values())[5:]}
    require(len(previous) == 1215, "different historical coverage")
    return dict(ordinary_v2=set(ordinary), isolated_v2_extra=legacy, isolated_v3_extra=extra,
                no_reference=set(keys) - current.keys()), previous


def outcome(row):
    return row["reference"] if row["status"] == "ok" else row["status"]


def answer(row):
    if row["status"] == "ok":
        return (*row["typed"], row.get("blank_nodes", 0))
    return None


def count(row):
    """Only complete cardinalities explicitly retained by the collector."""
    if row["status"] == "ok":
        return row["typed"][0]
    if row["status"] in ("oversized_rows", "oversized_bytes", "unsupported_bnode"):
        return row.get("id_rows", row.get("observed_rows"))
    return None


def one_run(pack, rows, cohorts, previous):
    statuses = {key: outcome(row) for key, row in rows.items()}
    matches = {k for k, status in statuses.items() if status == "match"}
    fingerprints = {k: answer(r) for k, r in rows.items() if r["status"] == "ok"}
    mode, = pack["summary"]["modes"].values()
    supplemental = cohorts["isolated_v2_extra"] | cohorts["isolated_v3_extra"]
    return dict(
        archive_sha256=pack["archive_sha256"], answer_sha256=digest(encoded(fingerprints)),
        samples_sha256=pack["samples_sha256"], receipt_sha256=pack["receipt_sha256"],
        complete=len(fingerprints), verified=len(matches), outcomes=Counter(statuses.values()),
        by_reference={name: Counter(statuses[k] for k in rows if k in group) for name, group in cohorts.items()},
        verified_beyond_ordinary_v2=sorted(matches & supplemental),
        verified_beyond_isolated_v2=sorted(matches & cohorts["isolated_v3_extra"]),
        verified_beyond_prior_schedules=sorted(matches - previous),
        count_only=mode["count_only"], count_disputes=mode["count_disputes"],
        wrong=mode["wrong_cases"], invalid=mode["invalid_cases"], blank_conflicts=mode["blank_conflicts"],
        issues=pack["summary"]["issues"],
    )


def pair(left, right):
    """Join on case identity. A tied row count is insufficient for typed agreement."""
    compared = equal = unverified = both_failed = 0
    added, lost, gained_matches, lost_matches = [], [], [], []
    unequal, tied_wrong, count_disputes = [], [], []
    only_counts = Counter()
    transitions = Counter()
    for key, a in left.items():
        b = right[key]
        x, y = answer(a), answer(b)
        before, after = outcome(a), outcome(b)
        transitions[f"{before}->{after}"] += 1
        if (before == "match") != (after == "match"):
            (gained_matches if after == "match" else lost_matches).append(key)
        if x is not None and y is not None:
            compared += 1
            if x == y:
                equal += 1
                unverified += int(before == after == "unverified")
            else:
                unequal.append(key)
                if x[0] == y[0]:
                    tied_wrong.append(key)
            continue
        if x is None and y is None:
            both_failed += 1
        else:
            (added if x is None else lost).append(key)
        n, m = count(a), count(b)
        if n is not None and m is not None:
            only_counts["tie" if n == m else "disagree"] += 1
            if n != m:
                count_disputes.append(key)
    return dict(
        changes=dict(completions_gained=len(added), completions_lost=len(lost),
                     matches_gained=len(gained_matches), matches_lost=len(lost_matches)),
        both_complete=compared, equal_answers=equal, equal_unverified=unverified,
        equal_row_counts=equal + len(tied_wrong), tied_count_different_answer=tied_wrong,
        all_count_ties=equal + len(tied_wrong) + only_counts["tie"],
        different_answers=unequal, both_incomplete=both_failed, count_only=only_counts,
        count_disputes=count_disputes, gained_completion=added, lost_completion=lost,
        gained_matches=gained_matches, lost_matches=lost_matches, transitions=transitions,
    )


def performance(packs, binding, rows):
    """Reuse the private-run estimators after gap_pack and bind have verified public inputs."""
    require(same(binding["requested"], {"A": {}, "P": TREATMENT}), "different timed treatment")
    protocol = dict(binding["settings"], suite="full", reference_sha256=V3)
    protocol.setdefault("cgroup_v2", None)
    batches = []
    for name, pack in packs.items():
        arm, mode = name.split("-")
        config = dict(pack["config"], suite="full", reference_sha256=V3)
        for row in rows[name].values():
            check_attempt(config, row)
        inputs = dict(archive_sha256=pack["archive_sha256"], receipt_sha256=pack["receipt_sha256"],
                      strategy=strategy(config, False), worker_sha256=config["binaries"][mode])
        worker = Run(mode, protocol, inputs, rows[name], pack["workers"] or [], None)
        batches.append((arm, [worker]))
    result = paired_metrics.summarize(batches)
    for name, observation in gap_cache.cohort(packs).items():
        worker = result["runs"][name.replace("-", "/")]
        all_cases = worker["groups"]["all"]
        rates = {key: paired_metrics.rate(all_cases[key], observation["interval_ns"])
                 for key in ("attempted", "complete", "correct")}
        worker["residency"] = dict(observation, campaign_per_s=rates)
    return result


def compare(packs, *, timing=False):
    keys = [case.key for case in ordered("full")]
    binding = bind(packs, keys)
    cohorts, previous = references(keys)
    rows = {name: {row["case"]: row for row in pack["samples"]} for name, pack in packs.items()}
    runs = {name: one_run(packs[name], ledger, cohorts, previous) for name, ledger in rows.items()}
    pairs = {}
    # Orient both same-mode contrasts from stock to policy, independent of collection order.
    for a, b in combinations(("A-ids", "P-ids", "A-http", "P-http"), 2):
        if a.startswith("P") and b.startswith("A"):
            a, b = b, a
        pairs[f"{a}/{b}"] = pair(rows[a], rows[b])
    completed, verified, conflicts = Counter(), Counter(), {}
    unanimous, unanimous_unverified, new = 0, 0, []
    for key in keys:
        observations = {n: answer(ledger[key]) for n, ledger in rows.items()}
        completed["".join("1" if value else "0" for value in observations.values())] += 1
        verified["".join("1" if outcome(r[key]) == "match" else "0" for r in rows.values())] += 1
        if len(set(observations.values()) - {None}) > 1:
            conflicts[key] = observations
        elif all(observations.values()):
            unanimous += 1
            unanimous_unverified += int(key in cohorts["no_reference"])
        if key not in previous and any(outcome(r[key]) == "match" for r in rows.values()):
            new.append(key)
    disputes = sorted({k for p in pairs.values() for k in p["count_disputes"]})
    result = dict(
        format="wdbench-gap-comparison-v1", assigned_per_run=len(keys), order=list(ORDER), binding=binding,
        reference_sha256=dict(ordinary_v2=gap_bindings.EXPORTS[None], isolated_v2=gap_isolated.BASE, isolated_v3=V3),
        references={k: len(v) for k, v in cohorts.items()}, prior_census_sha256=paired_cases.INTENTS,
        runs=runs, pairs=pairs, completion_masks=completed, verified_masks=verified,
        all_four=dict(complete=completed["1111"], equal_answers=unanimous, equal_unverified=unanimous_unverified,
                      verified=verified["1111"]), newly_verified_any_run=new,
        conflicting_answers=conflicts, conflicting_counts=disputes,
        clean=not conflicts and not disputes and not any(r["issues"] for r in runs.values()),
    )
    if timing:
        result.update(format="wdbench-gap-paired-v1", performance=performance(packs, binding, rows))
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archives", type=Path, nargs=4, metavar="PACK", help=", ".join(ORDER))
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="fresh report path")
    action.add_argument("--check", type=Path, help="recompute and compare to this public report")
    cli.add_argument("--sha256", help="expected report digest on replay")
    cli.add_argument("--timing", action="store_true", help="include paired native clocks and resource accounting")
    args = cli.parse_args(argv)
    if args.sha256 and not args.check:
        cli.error("--sha256 requires --check")
    result = compare({name: load(path) for name, path in zip(ORDER, args.archives, strict=True)}, timing=args.timing)
    raw = encoded(result)
    if args.check:
        require(args.check.read_bytes() == raw, "comparison differs from public report")
        require(args.sha256 is None or args.sha256 == digest(raw), "different public report digest")
    else:
        with args.output.open("xb") as stream:
            stream.write(raw)
    print(json.dumps(dict(sha256=digest(raw), clean=result["clean"], conflicts=len(result["conflicting_answers"]))))
    return int(not result["clean"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
        print(f"Invalid comparison ({error})", file=sys.stderr)
        sys.exit(2)
