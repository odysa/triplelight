"""Reconcile the frozen WDBench funnel, independent output sizes and projected reverse-star scope."""

import argparse
from collections import Counter, defaultdict
import csv
import io
import json
from pathlib import Path

from docs.vldb import rescore, wd_funnel, diagonal_score, diagonal_selection
from docs.vldb.anchors import packet, verification
from docs.vldb.cardinality import report, volume_checked
from docs.vldb.output_limits import calibrated_union, reference, subject_union
from docs.vldb.output_limits.costs import ROWS
from . import anchor_eligibility
from audit_pack import encoded, parse, require, same
import corpus_memory
from factor_scope import MANIFEST, pinned
import packed_matrix
from prepare import digest

DIAGONAL = "5ea25b95cdbb1e8319682af40fd4d6bf7e209ee4d6506919313c67c039ae1c43"
MATRIX = "d52f829c740869c420c1502d8740557d3826b5f4c52e884b8c329bfe31020827"
CUMULATIVE = "b0f11b24116011a331265d00355495bfb8c800194ca9cd41083803ea156632e1"


def schedules(source):
    files = wd_funnel.replay(source)
    for name, data in files.items():
        require(data == (wd_funnel.ROOT / name).read_bytes(), f"changed funnel {name}")
    rows = csv.DictReader(io.StringIO(files["intents.tsv"].decode()), delimiter="\t")
    tags = list(parse(files["summary.json"])["runs"])
    require(len(tags) == len(set(tags)) == 10, "changed full schedules")
    return {r["case"]: tuple(r[tag] for tag in tags) for r in rows}


def independent(keys):
    """Recover exact small results by ID. The cumulative OPTIONAL release is aggregate only."""
    ordinary, sizes, threshold, _ = report.anchors()
    _, early = corpus_memory.references()
    subject = subject_union.register()
    _, direct = calibrated_union.register()
    paths = volume_checked.counts(include_repeat=True, include_secondary=True)
    batches = dict(
        original={k: n for k, (_, n) in sizes.items()},
        early={k: r["rows"] for k, r in early.items()},
        subject=subject,
        direct=direct,
        path_diagnostic=paths,
    )
    proofs, agreement = reference.reconcile(keys, batches, threshold)
    require(not agreement["conflicts"], "inconsistent count sources")
    blanks = (sizes.keys() - ordinary.keys()) | {k for k, v in early.items() if v["kind"] == "blank_nodes"}
    return ordinary, proofs, blanks, subject


def empty_oracle(cases, ordinary, subject):
    """Only a certified zero determines every binding from the projection alone."""
    controls, extra = 0, {}
    require(subject.keys() <= {c.key for c in cases}, "out-of-scope subject evidence")
    for case in cases:
        key = case.key
        known = ordinary.get(key)
        if key in subject:
            n = subject[key]
            require(type(n) is int and n >= 0, "invalid subject count")
            require(not known or known[1][0] == n, "subject length disagreement")
        if (not known or known[1][0] != 0) and subject.get(key) != 0:
            continue
        bag = diagonal_score.empty_signature(case.variables)
        if known:
            require(same(known[1], bag), "empty projection mismatch")
            controls += 1
        else:
            extra[key] = bag
    return dict(ordinary_controls=controls, subject_capture=subject_union.RECEIPT, additions=extra)


def verify_diagonal(source, additions):
    """The diagonal experiment derived this empty proof before the cross-panel comparison."""
    raw = (rescore.RESULTS / "wd-diagonal/report.json").read_bytes()
    entries, record = diagonal_score.references(source, diagonal_selection.inputs(source))
    require(digest(raw) == DIAGONAL and same(record, parse(raw)["reference"]), "changed diagonal proof")
    prior = {key: [r.rows, r.empty] for key, r in entries.items() if r.stage == "derived_empty"}
    require(same(prior, additions), "different empty reference set")


def packed_panel():
    folder = rescore.RESULTS / "vldb-packed-v5"
    path = folder / "reference.json"
    matrix = packed_matrix.replay(folder, path)
    require(digest(encoded(matrix)) == MATRIX and not matrix["lost_or_mismatched"], "changed packed panel")
    proof = parse(path.read_bytes())
    require(digest(encoded(proof)) == matrix["physical"]["sha256"], "changed V5 reference")
    return folder, matrix, proof


def diagnostic(ordinary, additions, proofs, blanks):
    """An independently derived bag must match both the V5 proof and the completed panel arms."""
    folder, matrix, proof = packed_panel()
    expected = {k: v for k, (_, v) in ordinary.items()} | additions
    typed = {k: r["typed"] for k, r in proof["cases"].items() if "typed" in r}
    normalized = {k for k in typed if proof["cases"][k]["kinds"].get("2")}
    require(
        normalized == typed.keys() & blanks and all(typed[k][0] == proofs[k].exact for k in normalized),
        "different blank comparison policy",
    )
    external = typed.keys() - normalized
    require(
        additions.keys().isdisjoint(ordinary)
        and additions.keys() <= external
        and all(same(expected.get(k), typed[k]) for k in external),
        "independent bag disagreement",
    )
    outcomes = defaultdict(Counter)
    attempts = independent_matches = 0
    for trial in packed_matrix.TRIALS:
        raw = (folder / f"wd-{trial}" / "public.json").read_bytes()
        require(digest(raw) == matrix["files"][trial], "different packed trial")
        records, _ = packed_matrix.read_trial(trial, parse(raw))
        for arm, results in records.items():
            attempts += len(results)
            for key in external:
                raw_answer = results[key]
                if isinstance(raw_answer, list):
                    require(same(raw_answer, expected[key]), "different typed result")
                    independent_matches += 1
                    status = "verified_match"
                else:
                    status = raw_answer
                if key in additions:
                    outcomes[arm.split(".")[0]][status] += 1
    return dict(
        matrix=MATRIX,
        cases=proof["selected"],
        independently_checked_bags=len(external),
        normalized_snapshot_only=len(normalized),
        attempts=attempts,
        independent_match_attempts=independent_matches,
        arms=len(matrix["physical"]["checks"]),
        addition_outcomes=outcomes,
    )


def residual(states, proofs, blanks, ordinary, additions):
    raw = (rescore.RESULTS / "wd-output-limits/wildcard.json").read_bytes()
    require(digest(raw) == CUMULATIVE, "different independent size ledger")
    ledger = parse(raw)["cumulative"]
    exact = ledger["delivery"]["all"]["exact"]
    corpus = ledger["corpus"]
    small = {k for k, proof in proofs.items() if proof.exact is not None and proof.exact <= ROWS}
    require(
        len(small) == exact["checked"] - exact["row_cap"] and len(small & blanks) == corpus["reasons"]["blank"],
        "incomplete small-answer census",
    )
    require(
        additions.keys() <= small - blanks and all(proofs[k].exact == 0 for k in additions),
        "invalid empty answer scope",
    )
    gaps = defaultdict(dict)
    matched = set()
    for key, runs in states.items():
        if "verified_match" in runs:
            require(key in small and key in ordinary and key not in blanks, "unexplained historical match")
            matched.add(key)
        elif key in small and key not in blanks:
            require(len(set(runs)) == 1, "different incomplete statuses across schedules")
            status = runs[0]
            if status == "unsupported/memory_limit":
                if key in ordinary:
                    group = "ordinary_reference"
                elif key in additions:
                    group = "empty_proof"
                else:
                    group = "needs_typed_path"
            else:
                require(status in ("unsupported/unsupported_bnode", "unsupported/oversized_bytes"), "new refusal")
                group = status.split("/")[1]
            gaps[group][key] = proofs[key].exact
    over = corpus["independent_excluded"]
    unknown = corpus["assigned"] - len(small) - over
    require(
        len(states) == corpus["assigned"]
        and unknown == corpus["reasons"]["unresolved"] + corpus["reasons"]["refusal"],
        "incomplete independent partition",
    )
    families = {family: v["unresolved"] for family, v in ledger["delivery"].items() if family != "all"}
    require(sum(families.values()) == unknown, "different unresolved census")
    return dict(
        assigned=len(states),
        independent_over_cap=over,
        unknown=unknown,
        unknown_by_family=families,
        snapshot_only_over_cap=corpus["reasons"]["refusal"],
        independent_small_blank=len(small & blanks),
        matched_in_any=len(matched),
        small_never_matched=gaps,
    )


def audit(source):
    cases = pinned(source)
    states = schedules(source)
    require(list(states) == [c.key for c in cases], "wrong schedule order")
    ordinary, proofs, blanks, subject = independent(list(states))
    empty = empty_oracle(cases, ordinary, subject)
    extra = empty["additions"]
    verify_diagonal(source, extra)
    gaps = residual(states, proofs, blanks, ordinary, extra)
    jobs, controls, targets = packet.choose(source)
    plan = verification.PLAN.read_bytes()
    verification.check_plan(plan)
    require(
        same(packet.describe(jobs, controls, targets), parse(plan)["packet"])
        and same(targets, gaps["small_never_matched"]["needs_typed_path"]),
        "different pending target set",
    )
    return dict(
        format="wdbench-gap-audit-v1",
        manifest=MANIFEST,
        row_cap=ROWS,
        cumulative=CUMULATIVE,
        cases_by_matching_schedules=Counter(sum(s == "verified_match" for s in v) for v in states.values()),
        ordinary_before=len(ordinary),
        ordinary_with_empty_oracle=len(ordinary) + len(extra),
        empty_oracle=empty,
        diagonal_report=DIAGONAL,
        packed_diagnostic=diagnostic(ordinary, extra, proofs, blanks),
        full_schedule_gaps=gaps,
        typed_path_plan=verification.PIN,
        projected_reverse_star=anchor_eligibility.summarize(cases, proofs, states),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path, help="pinned WDBench checkout containing Queries/")
    print(json.dumps(audit(cli.parse_args().source), indent=2, sort_keys=True))
