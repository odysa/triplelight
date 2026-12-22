"""Reconcile the frozen SELECT panel with independent HDT and typed evidence."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path

from . import component_reference as cr, report, volume_checked
from .capture import canonical
from audit_pack import parse, require, same, uint
from component_plan import ARMS, CAP, MODES, SELECTED, inputs
from component_report import NO_FRAME, STATES, read, summary
from component_verify import check_public
from prepare import digest

SIZED = {"ok", "oversized_rows", "oversized_bytes"}


@dataclass(frozen=True)
class Reference:
    source: str
    size: int | None
    typed: list | None = None

    @property
    def grade(self):
        if self.size is None:
            return "unknown"
        return "over" if self.size > CAP else "zero" if self.size == 0 else "within"


def references(cases, extra):
    ordinary, sizes, lower, provenance = report.anchors()
    path = volume_checked.sources(include_repeat=True, include_secondary=True)
    _, target, _ = cr.frozen()
    selected = {c.key for c, _, _ in cases}
    require(len(selected) == 20 and selected - sizes.keys() - path.keys() == {target}
            and not selected & lower, "unexpected overlap or missing reference")
    require(not selected & sizes.keys() & path.keys(), "overlapping independent counts")
    result = []
    for case, _, _ in cases:
        key = case.key
        if key in ordinary:
            name, answer = ordinary[key]
            require(sizes[key] == (name, answer[0]), "typed count disagreement")
            result.append(Reference(name, answer[0], answer))
        elif key in path:
            result.append(Reference(*path[key]))
        else:
            require(key == target, "unknown position")
            result.append(Reference("two_scans", extra["result"]["rows"]) if extra else Reference("absent", None))
    source = dict(path_sha256=volume_checked.RECEIPT, supplement_sha256=provenance["supplement_sha256"],
                  two_scans=digest(canonical(extra)) if extra else None)
    return result, source


def population(cases, refs, source):
    groups = defaultdict(Counter)
    for (_, label, _), ref in zip(cases, refs, strict=True):
        groups[label][ref.grade] += 1
    return dict(selection=SELECTED, references=source, cases=len(cases),
                by_source=Counter(r.source for r in refs), by_group=groups,
                typed=sum(r.typed is not None for r in refs))


def judge(row, ref):
    """A witness concerns the active factor alone. Only emptiness transfers."""
    status = row["status"]
    issues = Counter()
    if row.get("decision") == "empty" and ref.size:
        issues["contradicted_empty"] += 1
    if status not in SIZED:
        return "no_size", issues
    if (row["rows"] > CAP) != (status == "oversized_rows"):
        issues["impossible_cap_status"] += 1
    if ref.size is None:
        return "unreferenced", issues
    if ref.size != row["rows"]:
        issues["size_conflict"] += 1
        return "size_conflict", issues
    if status != "ok":
        return "refusal_size_match", issues
    if row["validation"] != "ok":
        return "untyped_size_match", issues
    if ref.typed is None:
        return "typed_size_only", issues
    if not same(ref.typed, row["typed"]):
        issues["typed_conflict"] += 1
        return "typed_conflict", issues
    return "typed_match", issues


def evaluate(cases, refs, source, capture):
    result = summary(capture, cases)
    paired = {}
    issues = Counter(result["errors"])
    cells = defaultdict(Counter)
    grades = defaultdict(Counter)
    for row in capture["samples"]:
        _, i, mode, arm = row["ticket"]
        group = cases[i][1]
        ref = refs[i]
        conclusion, errors = judge(row, ref)
        issues.update(errors)
        cells[f"{group}/{mode}/{arm}"][conclusion] += 1
        grades[f"{ref.grade}/{mode}/{arm}"][row["status"]] += 1
        paired[i, mode, arm] = conclusion
    changes = defaultdict(Counter)
    for i in range(len(cases)):
        for mode in MODES:
            baseline = paired[i, mode, "off"] == "typed_match"
            for arm in ARMS[1:]:
                match = paired[i, mode, arm] == "typed_match"
                changes[f"{mode}/{arm}"]["gain" if match and not baseline else
                                        "loss" if baseline and not match else
                                        "both" if baseline else "neither"] += 1
    return dict(format="component-audit-v1", panel=digest(canonical(result)),
                population=population(cases, refs, source), attempts=len(capture["samples"]),
                adjudication=cells, outcomes=grades, typed_transitions=changes, errors=issues)


def count_map(values, choices):
    require(set(values) <= choices and all(uint(n, 1) for n in values.values()), "unknown or nonpositive count")


def update(before, extra):
    """Only the previously unreferenced position can change population strata."""
    label = "unresolved"
    require(before["by_group"][label]["unknown"] == before["by_source"]["absent"] == 1,
            "different prior unknowns")
    prior = parse(canonical(before))
    prior["references"]["two_scans"] = digest(canonical(extra))
    prior["by_source"]["two_scans"] = prior["by_source"].pop("absent")
    counts = Counter(prior["by_group"][label])
    counts.pop("unknown")
    counts[Reference("two_scans", extra["result"]["rows"]).grade] += 1
    prior["by_group"][label] = counts
    return prior


def verify(public, audit):
    """Cross-foot status, size and typed totals without access to the SELECT texts."""
    check_public(public)
    require(audit["format"] == "component-audit-v1" and audit["panel"] == digest(canonical(public))
            and audit["attempts"] == public["attempts"] and not audit["errors"], "different or disputed panel")
    pop = audit["population"]
    require(pop["selection"] == SELECTED and pop["cases"] == sum(pop["by_source"].values()) == 20
            and sum(sum(v.values()) for v in pop["by_group"].values()) == 20, "unmatched population")
    require(audit["adjudication"].keys() == public["cells"].keys(), "changed cells")
    n_grade = Counter()
    for counts in pop["by_group"].values():
        count_map(counts, {"within", "over", "zero", "unknown"})
        n_grade.update(counts)
    expected = {f"{g}/{mode}/{arm}" for g in n_grade for mode in MODES for arm in ARMS}
    require(expected == audit["outcomes"].keys(), "changed size grades")
    keys = {f"{mode}/{arm}" for mode in MODES for arm in ARMS[1:]}
    require(audit["typed_transitions"].keys() == keys, "unknown transition")
    for mode in MODES:
        typed = Counter()
        for arm in ARMS:
            states = Counter()
            for group, counts in pop["by_group"].items():
                key = f"{group}/{mode}/{arm}"
                cell = public["cells"][key]
                scores = Counter(audit["adjudication"][key])
                count_map(scores, {"no_size", "unreferenced", "refusal_size_match",
                                   "typed_size_only", "untyped_size_match", "typed_match"})
                statuses = Counter(cell["statuses"])
                count_map(statuses, STATES | NO_FRAME)
                states.update(statuses)
                require(sum(scores.values()) == cell["tickets"] == sum(counts.values())
                        and scores["no_size"] == sum(v for k, v in statuses.items() if k not in SIZED),
                        "unmatched adjudications")
                if not n_grade["unknown"]:
                    require(not scores["unreferenced"] and scores["typed_match"] + scores["typed_size_only"] == cell["typed"]
                            and scores["untyped_size_match"] == statuses["ok"] - cell["typed"]
                            and scores["refusal_size_match"] == statuses["oversized_rows"] + statuses["oversized_bytes"],
                            "unmatched completed sizes")
                typed[arm] += scores["typed_match"]
            require(typed[arm] <= pop["typed"], "excess typed confirmations")
            for grade, count in n_grade.items():
                outcomes = audit["outcomes"][f"{grade}/{mode}/{arm}"]
                count_map(outcomes, STATES | NO_FRAME)
                require(sum(outcomes.values()) == count, "unmatched size grade")
                states.subtract(outcomes)
                if grade == "over":
                    require(not outcomes.keys() & {"ok", "oversized_bytes"}, "delivery over row cap")
                elif grade != "unknown":
                    require("oversized_rows" not in outcomes, "row-cap refusal within bound")
            require(not any(states.values()), "unmatched size outcomes")
        for arm in ARMS[1:]:
            pairs = Counter(audit["typed_transitions"][f"{mode}/{arm}"])
            count_map(pairs, {"gain", "loss", "both", "neither"})
            require(sum(pairs.values()) == pop["cases"] and pairs["both"] + pairs["gain"] == typed[arm]
                    and pairs["both"] + pairs["loss"] == typed["off"], "unmatched typed transitions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action in ("profile", "derive"):
        run = subs.add_parser(action)
        run.add_argument("source", type=Path)
        run.add_argument("keys", type=Path)
        run.add_argument("--supplement", type=Path)
        if action == "derive":
            run.add_argument("private", type=Path)
    check = subs.add_parser("verify")
    check.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.action == "verify":
        public = parse((args.folder / "pooled.json").read_bytes())
        audit = parse((args.folder / "audit.json").read_bytes())
        before = parse((args.folder / "profile-before.json").read_bytes())
        require(same(update(before, cr.verify(args.folder)), audit["population"]), "changed reference roster")
        verify(public, audit)
        print("pooled denominators reconciled")
        return
    cases = inputs(args.source, args.keys)
    extra = cr.verify(args.supplement) if args.supplement else None
    refs, provenance = references(cases, extra)
    if args.action == "profile":
        value = population(cases, refs, provenance)
    else:
        value = evaluate(cases, refs, provenance, read(args.private))
    print(json.dumps(value, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
