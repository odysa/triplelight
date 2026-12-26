"""Join the locked W1 primary comparisons to frozen written and lowered path labels."""

import argparse
from collections import Counter, defaultdict
import csv
import io
import json
from pathlib import Path
import sys

from . import gap_compare as primary, gap_roster, paired_cases
from docs.vldb import wd_funnel
from audit_pack import encoded, ordered, parse, require
from prepare import digest


STATIC = "737100c1afa2a9c7948f046bf35e4066f266f70587db5ef9538e648885ffc0f1"
PANELS = ("anchors", "anchors-forced", "crj")
MODES = ("ids", "http")
CHANGES = ("gained_matches", "lost_matches", "gained_completion", "lost_completion")
AXES = ("written", "demand", "factorization", "lowered", "static_cohort", "prior_observer", "reverse_star")


def pinned(path, expected):
    raw = path.read_bytes()
    require(digest(raw) == expected, "changed structural labels")
    return raw


def panel(name):
    path = Path(__file__).with_name("paired_cases") / (name + ".json")
    data = parse(pinned(path, paired_cases.PINS[name]))
    require(data["panel"] == name and data["full_manifest_sha256"] == paired_cases.FULL, "different panel")
    return set(data["query_sha256"])


def inventory():
    """Each case gets one label per axis. Only the separate site views may overlap."""
    order = [c.key for c in ordered("full")]
    raw = pinned(wd_funnel.ROOT / "intents.tsv", paired_cases.INTENTS)
    census = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
    static = parse(pinned(wd_funnel.RESULTS / "crj-reference/static.json", STATIC))
    require(static["manifest_sha256"] == paired_cases.FULL and
            [r["case"] for r in census] == list(static["records"]) == order, "different full schedule")
    anchors, forced, crj = map(panel, PANELS)
    require(forced < anchors <= set(order) and crj == {r["case"] for r in census if "eligible/" in r["observer"]},
            "different historical screens")
    sites = defaultdict(list)
    for site in wd_funnel.written(None)[1]:
        sites[site["case"]].append(site)
    require(list(sites) == [k for k in order if k.startswith(("paths/", "c2rpqs/"))], "different path cases")
    labels = {}
    for row in census:
        key = row["case"]
        group = sites.get(key, [])
        lowered = ",".join(static["records"][key]["sites"]) or "-"
        require(int(row["written"]) == len(group) and row["lowered"] == lowered, "different site census")
        products = {s["prefix_product"] for s in group} - {"-"}
        if any(s["anchor_product"] == "1" for s in group):
            products.add("anchor")
        labels[key] = dict(
            family=key.split("/")[0],
            written=",".join(s["shape"] for s in group) or "-",
            demand=",".join(sorted({s["demand"] for s in group})) or "-",
            factorization=",".join(sorted(products)) or "-",
            lowered=lowered, static_cohort=static["selection"].get(key, "-"),
            prior_observer="eligible" if key in crj else ("-" if row["observer"] == "-" else "other"),
            reverse_star="forced" if key in forced else ("other_candidate" if key in anchors else "-"),
        )
    return labels, sites


def outcomes(packs, base, keys):
    """Reconcile every case-level delta to the primary before slicing it by shape."""
    slots = {}
    for name in primary.ORDER:
        samples = packs[name]["samples"]
        require([r["case"] for r in samples] == keys, "different shape assignments")
        slots[name] = {r["case"]: primary.outcome(r) for r in samples}
        require(Counter(slots[name].values()) == base["runs"][name]["outcomes"], "different primary statuses")
    changes = {}
    for mode in MODES:
        left, right = slots["A-" + mode], slots["P-" + mode]
        pair = base["pairs"][f"A-{mode}/P-{mode}"]
        buckets = []
        for completed in ({"match"}, {"match", "mismatch", "unverified"}):
            a = {k for k in keys if left[k] in completed}
            p = {k for k in keys if right[k] in completed}
            buckets.extend((p - a, a - p))
        for field, bucket in zip(CHANGES, buckets, strict=True):
            require([k for k in keys if k in bucket] == pair[field], "different primary transitions")
        changes[mode] = buckets
    return slots, changes


def tables(labels, sites, slots, changes):
    """Sparse status vectors follow collection order. Deltas always compare A to P."""
    def summarize(keys):
        counts = [Counter(run[k] for k in keys) for run in slots.values()]
        statuses = {s: [c[s] for c in counts] for s in sorted(set().union(*counts))}
        return dict(cases=len(keys), statuses=statuses,
                    **{m: [len(keys & group) for group in groups] for m, groups in changes.items()})

    def partition(keys, axis):
        groups = defaultdict(set)
        for key in sorted(keys):
            groups[labels[key][axis]].add(key)
        return {name: summarize(group) for name, group in sorted(groups.items())}

    def overlapping(keys, *axes):
        groups = defaultdict(Counter)
        for key in sorted(keys):
            for site in sites[key]:
                groups[" ".join(site[axis] for axis in axes)][key] += 1
        return {name: dict(sites=sum(group.values()), **summarize(set(group)))
                for name, group in sorted(groups.items())}

    cases = set(labels)
    path_tables = {}
    for family in ("c2rpqs", "paths"):
        keys = {k for k in cases if labels[k]["family"] == family}
        path_tables[family] = dict(
            partitions={axis: partition(keys, axis) for axis in AXES},
            overlapping={axis: overlapping(keys, axis) for axis in ("shape", "demand")},
        )
    # The combined screens overlap. In particular, a single case can have both single and dual sites.
    prefixes = {k for k in sites if any(s["prefix_product"] in ("by_key", "independent") for s in sites[k])}
    anchors = {k for k in sites if any(s["anchor_product"] == "1" for s in sites[k])}
    projected = {k for k, v in labels.items() if v["reverse_star"] != "-"}
    screens = dict(
        prefix_product=summarize(prefixes), anchor_product=summarize(anchors),
        factorized_union=summarize(prefixes | anchors), reverse_star=summarize(projected),
        forced_reverse_star=summarize({k for k in projected if labels[k]["reverse_star"] == "forced"}),
        historical_crj=summarize({k for k, v in labels.items() if v["prior_observer"] == "eligible"}),
        shape=overlapping(sites, "shape"), demand=overlapping(sites, "demand"),
        shape_demand=overlapping(sites, "shape", "demand"),
    )
    return dict(all=summarize(cases), families=partition(cases, "family"), overlapping=screens, **path_tables)


def compare(packs, roster_sha256):
    base = primary.compare(packs)
    labels, sites = inventory()
    slots, changes = outcomes(packs, base, list(labels))
    conflicts = set(base["conflicting_answers"]) | set(base["conflicting_counts"])
    changed = conflicts.union(*(group for buckets in changes.values() for group in buckets))
    cases = {
        key: dict(label, statuses=[run[key] for run in slots.values()],
                  written_sites=[{k: v for k, v in site.items() if k != "case"} for site in sites.get(key, [])],
                  answer_conflict=key in base["conflicting_answers"], count_conflict=key in base["conflicting_counts"])
        for key, label in labels.items() if key in changed
    }
    return dict(
        format="wdbench-w1-shapes-v1", roster_sha256=roster_sha256, primary_report_sha256=digest(encoded(base)),
        clean=base["clean"], query_manifest_sha256=paired_cases.FULL, isolated_v3_sha256=primary.V3,
        labels_sha256=dict(static=STATIC, sites=wd_funnel.SITES_SHA, intents=paired_cases.INTENTS,
                           **{p: paired_cases.PINS[p] for p in PANELS}),
        assigned_per_run=base["assigned_per_run"],
        primary_references=base["assigned_per_run"] - base["references"]["no_reference"],
        status_order=list(primary.ORDER), change_order=list(CHANGES), tables=tables(labels, sites, slots, changes),
        changes_or_conflicts=cases,
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archives", type=Path, nargs=4, metavar="PACK", help=", ".join(primary.ORDER))
    cli.add_argument("--roster", required=True, type=Path)
    cli.add_argument("--roster-sha256", required=True)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", type=Path)
    cli.add_argument("--sha256", help="expected report digest on replay")
    args = cli.parse_args(argv)
    if args.sha256 is not None and not args.check:
        cli.error("--sha256 requires --check")
    packs = gap_roster.locked(args.archives, args.roster, args.roster_sha256)
    result = compare(packs, args.roster_sha256)
    raw = encoded(result)
    if args.check:
        require(raw == args.check.read_bytes() and (args.sha256 is None or args.sha256 == digest(raw)),
                "different shape report")
    else:
        with args.output.open("xb") as stream:
            stream.write(raw)
    print(json.dumps(dict(sha256=digest(raw), clean=result["clean"])))
    return int(not result["clean"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, KeyError, TypeError, ValueError):
        print("Rejected W1 evidence or shape report", file=sys.stderr)
        sys.exit(2)
