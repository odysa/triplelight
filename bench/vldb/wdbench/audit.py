#!/usr/bin/env python3
"""Project WDBench campaign receipts and compare complete typed answers offline."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path

from audit_pack import SUPPORT, encoded, ordered, pack, parse, require, validate
from prepare import cases, digest


WIDTHS = "3e3ef1f238f25cc49995e64eb94dee453a4ae42379b7b98a0f191867527b595b"


def dimensions(scope):
    require(scope.keys() == {"labels", "columns"} and digest(encoded(scope["labels"])) == SUPPORT["cases_sha256"]
            and digest(encoded(scope["columns"])) == WIDTHS, "wrong scope or projection widths")
    return scope


def groups(keys, scope):
    result = defaultdict(list)
    for key in keys:
        result["all"].append(key)
        result[key.split("/")[0]].append(key)
        if scope:
            label = scope["labels"][key]
            insensitive = label in ("disjoint_positive_fragment", "anchored_fragment")
            result["mapping_insensitive" if insensitive else "mapping_unknown"].append(key)
            result[label].append(key)
            result["columns_" + str(scope["columns"][key])].append(key)
    return result


def status(value):
    return "ok" if isinstance(value, list) else value


def coverage(rows, keys):
    sizes = [rows[k][0] for k in keys if isinstance(rows[k], list)]
    return dict(selected=len(keys), complete=len(sizes), rows=sum(sizes), empty=sizes.count(0),
                statuses=Counter(status(rows[k]) for k in keys))


def join(left, right, keys):
    tally = Counter(match=0, mismatch=0, match_rows=0, match_empty=0, left_only=0, right_only=0, neither=0)
    incomplete, mismatches = Counter(), []
    for k in keys:
        a, b = left[k], right[k]
        left_ok, right_ok = status(a) == "ok", status(b) == "ok"
        if left_ok and right_ok:
            if a == b:
                tally["match"] += 1
                tally["match_rows"] += a[0]
                tally["match_empty"] += int(a[0] == 0)
            else:
                tally["mismatch"] += 1
                mismatches.append(k)
        else:
            tally["left_only" if left_ok else "right_only" if right_ok else "neither"] += 1
            incomplete[status(a) + "/" + status(b)] += 1
    return dict(selected=len(keys), counts=tally, incomplete_status_pairs=incomplete, mismatch_ids=mismatches)


def compare(left, right, scope=None):
    for data in (left, right):
        validate(data)
    keys = [c.key for c in ordered("gate" if "gate" in (left["suite"], right["suite"]) else "full")]
    grouped = groups(keys, dimensions(scope) if scope is not None else None)
    a, b = left["modes"], right["modes"]
    pairs = {}
    choices = combinations(a, 2) if left == right else product(a, b)
    for m, n in choices:
        pairs[m + "/" + n] = {k: join(a[m]["outcomes"], b[n]["outcomes"], ids) for k, ids in grouped.items()}
    require(pairs, "no distinct modes or campaigns")

    def summary(data):
        totals = {name: {k: coverage(mode["outcomes"], ids) for k, ids in grouped.items()}
                  for name, mode in data["modes"].items()}
        return dict(suite=data["suite"], graph=data["graph"], budgets=data["budgets"], coverage=totals,
                    workers_sha256={k: v["worker_sha256"] for k, v in data["modes"].items()})

    return dict(format="wdbench-comparison-v1", selected=len(keys), gate_overlap_only=left["suite"] != right["suite"],
                cross_graph=left["graph"] != right["graph"],
                same_budget=(left["budgets"] == right["budgets"] if ("jena" in a) == ("jena" in b) else None),
                left=summary(left), right=summary(right), pairs=pairs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("scope", help="freeze wave 64 mapping labels and SELECT widths")
    freeze.add_argument("source", type=Path)
    freeze.add_argument("labels", type=Path)
    project = commands.add_parser("pack", help="validate one campaign and discard private fields")
    project.add_argument("campaign", type=Path)
    project.add_argument("--reference", type=Path, help="packed Jena input if run.py used --reference")
    audit = commands.add_parser("compare", help="join two packs or pass one twice for HTTP vs IDs")
    audit.add_argument("left", type=Path)
    audit.add_argument("right", type=Path)
    audit.add_argument("--scope", type=Path)
    for command in (freeze, project, audit):
        command.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        mismatch = False
        if args.command == "scope":
            columns = {c.key: len(c.variables) for c in cases(args.source, "full")}
            output = dimensions(dict(labels=parse(args.labels.read_bytes()), columns=columns))
        elif args.command == "pack":
            prior = parse(args.reference.read_bytes()) if args.reference else None
            output = pack(args.campaign, prior)
        else:
            blobs = {"left": args.left.read_bytes(), "right": args.right.read_bytes()}
            if args.scope:
                blobs["scope"] = args.scope.read_bytes()
            data = {k: parse(v) for k, v in blobs.items()}
            require("scope" not in data or data["scope"] is not None, "missing scope")
            output = compare(**data)
            output["inputs_sha256"] = {k: digest(v) for k, v in blobs.items()}
            mismatch = any(report["all"]["mismatch_ids"] for report in output["pairs"].values())
        with args.output.open("xb") as destination:
            destination.write(encoded(output))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        # Inputs can contain host or query text, including as a malformed key.
        parser.error("invalid evidence or unavailable output")
    return int(mismatch)


if __name__ == "__main__":
    raise SystemExit(main())
