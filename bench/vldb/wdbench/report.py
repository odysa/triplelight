#!/usr/bin/env python3
"""Render checked WDBench packs as compact Markdown coverage and agreement tables."""
import argparse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import re
import sys

import audit
import audit_pack as evidence
from audit_pack import DERIVED, ORIGINAL, parse, require
from prepare import FILES, digest


@dataclass
class Arm:
    label: str
    mode: str
    graph: str
    outcomes: dict
    budgets: dict
    pack_sha256: str
    worker_sha256: str

    @property
    def name(self):
        if self.mode == "jena":
            return "Jena " + self.label
        return self.label + (" HTTP" if self.mode == "http" else " IDs")


def campaigns(args):
    arms, identities, suites = {}, set(), set()
    sources = [("original", args.original, ORIGINAL), ("mapped", args.derived, DERIVED)]
    sources += [(name, Path(path), None) for name, path in args.candidate]
    for label, path, graph in sources:
        if path is None:
            continue
        require(re.fullmatch(r"[a-z][a-z0-9-]{0,23}", label) and (graph or label not in ("original", "mapped")),
                "invalid label")
        raw = path.read_bytes()
        pack = parse(raw)
        evidence.validate(pack)
        suites.add(pack["suite"])
        require((graph and pack["graph"] == graph and "jena" in pack["modes"]) or
                (not graph and "jena" not in pack["modes"]), "unexpected role")
        for mode, data in pack["modes"].items():
            identity = (pack["graph"], mode, pack["inputs_sha256"]["samples.jsonl"])
            require((label, mode) not in arms and identity not in identities, "duplicate measurements")
            identities.add(identity)
            arms[label, mode] = Arm(label, mode, pack["graph"], data["outcomes"], pack["budgets"],
                                    digest(raw), data["worker_sha256"])
    require(len(suites) == 1, "specify at least one pack and keep full and gate reports separate")
    return arms, suites.pop()


def comparisons(arms, baseline):
    original, mapped = arms.get(("original", "jena")), arms.get(("mapped", "jena"))
    candidates = [a for a in arms.values() if a.mode != "jena"]
    if mapped:
        for a in candidates:
            yield mapped, a
    for a in candidates:
        if a.mode == "http" and (a.label, "ids") in arms:
            yield a, arms[a.label, "ids"]
    if baseline:
        previous = [(arms[baseline, a.mode], a) for a in candidates
                    if a.label != baseline and (baseline, a.mode) in arms]
        require(previous, "no comparable baseline mode")
        yield from previous
    if original:
        for a in arms.values():
            if a is not original:
                yield original, a


def table(header, rows):
    def line(row):
        require(len(row) == len(header), "table width")
        return "| " + " | ".join(f"{x:,}" if type(x) is int else str(x) for x in row) + " |"
    return "\n".join([line(header), line(["---"] * len(header)), *(line(row) for row in rows)])


def outcomes(arms, keys):
    totals = [audit.coverage(a.outcomes, keys) for a in arms]
    counts = [Counter(t["statuses"]) for t in totals]
    names = ["ok", "syntax", "unsupported", "memory_limit", "worker_oom", "timeout", "client_timeout",
             "oversized_rows", "oversized_bytes", "unsupported_bnode"]
    names += sorted(evidence.FAILURES - set(names))
    rows = [["`" + name + "`", *(c[name] for c in counts)] for name in names
            if name in ("ok", "syntax", "unsupported", "memory_limit", "worker_oom") or any(c[name] for c in counts)]
    rows.append(["Submitted", *[len(keys)] * len(totals)])
    rows.append(["Typed rows", *(t["rows"] for t in totals)])
    rows.append(["Empty typed bags", *(t["empty"] for t in totals)])
    if any(a.mode == "ids" for a in arms):
        materialized = ("ok", "unsupported_bnode", "oversized_rows", "oversized_bytes")
        known = [sum(c[s] for s in materialized) if a.mode == "ids" else None for a, c in zip(arms, counts)]
        rows.append(["Materialized ID results, minimum", *("—" if n is None else n for n in known)])
        rows.append(["Other ID attempts", *("—" if n is None else len(keys) - n for n in known)])
    return table(["Outcome", *(a.name for a in arms)], rows)


def transitions(baseline, pairs, keys):
    """Show when fewer budget failures have merely exposed the result caps."""
    rows = []
    for a, b, _ in pairs:
        if a.label != baseline or a.mode != b.mode:
            continue
        for source in ("memory_limit", "worker_oom", "timeout", "client_timeout"):
            c = Counter(audit.status(b.outcomes[k]) for k in keys if a.outcomes[k] == source)
            if not c:
                continue
            parts = [c["ok"], c["oversized_rows"] + c["oversized_bytes"], c["memory_limit"], c["worker_oom"],
                     c["timeout"] + c["client_timeout"]]
            rows.append([a.name, "`" + source + "`", b.name, sum(c.values()), *parts, sum(c.values()) - sum(parts)])
    if rows:
        return table(["Prior", "Prior status", "Later", "Cases", "Typed", "Capped", "Budget", "OOM", "Deadline",
                      "Other"], rows)


def agreement(pairs, cross, subsets):
    selected = [(a, b, report) for a, b, report in pairs if (a.graph != b.graph) == cross]
    if not selected:
        return []
    totals, groups = [], []
    for a, b, report in selected:
        c = report["counts"]
        totals.append([a.name, b.name, c["match"], c["mismatch"], c["left_only"], c["right_only"],
                       c["neither"], c["match_rows"], c["match_empty"]])
        cells = [audit.join(a.outcomes, b.outcomes, ids)["counts"]["match"] for ids in subsets.values()]
        require(sum(cells[:-2]) == sum(cells[-2:]) == c["match"], "inconsistent match partitions")
        groups.append([a.name, b.name, *cells])
    heading = "## Original HDT against mapped graph" if cross else "## Same mapped graph"
    return [heading, table(["Left", "Right", "Match", "Mismatch", "Left only", "Right only", "Neither",
                            "Matched rows", "Empty"], totals),
            "Matching bags by subset, with selected counts in parentheses.",
            table(["Left", "Right", *(f"{name} ({len(keys):,})" for name, keys in subsets.items())], groups)]


def render(args):
    arms, suite = campaigns(args)
    runs = list(arms.values())
    raw = args.scope.read_bytes()
    keys = list(runs[0].outcomes)
    groups = audit.groups(keys, audit.dimensions(parse(raw)))
    titles = dict(single_bgps="Single BGP", multiple_bgps="Multi BGP", opts="OPTIONAL", paths="Paths",
                  c2rpqs="C2RPQ")
    subsets = {titles.get(family, family): groups[family] for family in FILES}
    subsets.update(covered=groups["mapping_insensitive"], unknown=groups["mapping_unknown"])
    pairs = [(a, b, audit.join(a.outcomes, b.outcomes, keys)) for a, b in comparisons(arms, args.baseline)]
    unknown = set(subsets["unknown"])
    mismatches = [(a.name, b.name, "same" if a.graph == b.graph else "cross", key,
                   "unknown" if key in unknown else "covered") for a, b, r in pairs for key in r["mismatch_ids"]]
    sections = [f"# WDBench {suite} answer coverage"]
    if mismatches:
        sections += [f"**MISMATCH. {len(mismatches):,} answer comparisons differ.**",
                     table(["Left", "Right", "Graph", "Case ID", "Mapping scope"], mismatches)]
    sections += [f"Every run submitted all {len(keys):,} frozen cases once. Only `ok` carries a complete typed bag.",
                 outcomes(runs, keys),
                 "For Jena and embedded IDs, `syntax` marks a parse rejection before execution. HTTP also "
                 "uses this label for other 400 responses. An unsupported feature or query budget refusal "
                 "can occur at several stages. A worker OOM requires a separate kernel event."]
    if any(a.mode == "ids" for a in runs):
        sections.append("For embedded IDs, typed, blank-node and capped outcomes all require a materialized "
                        "ID result. The remaining attempts give no such guarantee. A capped HTTP or Jena "
                        "stream can stop before evaluation ends.")
    if pairs:
        sections += ["Left only and right only count typed completion on one side. Empty counts matching empty "
                     "bags. Covered and unknown refer only to the 55-object mapping. These columns partition the "
                     "same cases as the family columns. Never sum across pairs."]
        if any((a.mode == "jena") == (b.mode == "jena") and a.budgets != b.budgets for a, b, _ in pairs):
            sections.append("**Budget difference.** Check the input table before interpreting changes.")
        for cross in (False, True):
            sections.extend(agreement(pairs, cross, subsets))
        changed = transitions(args.baseline, pairs, keys)
        if changed:
            sections += ["## Earlier failure outcomes", changed]
    else:
        sections.append("No second run was supplied for comparison.")
    inputs = []
    for a in runs:
        b = a.budgets
        if a.mode != "jena":
            require(b["cgroup_v2"]["memory.max"] % (1 << 20) == 0, "non-MiB worker budget")
        budget = (f"heap {b['heap_mib']:,}" if a.mode == "jena" else
                  f"{b['cache_mib']:,} / {b['memory_mib']:,} / {b['cgroup_v2']['memory.max'] >> 20:,}")
        inputs.append([a.name, budget, b.get("rayon_num_threads", "—"), a.pack_sha256[:12], a.worker_sha256[:12]])
    sections += ["## Inputs", "Budgets are MiB of cache, query memory and worker cgroup, or Java heap. "
                 "The last two columns show SHA-256 prefixes.",
                 table(["Run", "Budgets", "Rayon threads", "Pack", "Worker"], inputs),
                 f"Scope SHA-256 `{digest(raw)}`."]
    return "\n\n".join(sections) + "\n", len(mismatches)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scope", required=True, type=Path)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--derived", type=Path)
    parser.add_argument("--candidate", nargs=2, action="append", default=[], metavar=("LABEL", "PACK"))
    parser.add_argument("--baseline", help="candidate label for additional within-mode comparisons")
    args = parser.parse_args(argv)
    try:
        text, errors = render(args)
        with args.output.open("x", encoding="utf-8") as destination:
            destination.write(text)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        parser.error("invalid campaign, scope, label, baseline or output")
    if errors:
        print(f"MISMATCH in {errors} answer comparisons. See the report for IDs.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
