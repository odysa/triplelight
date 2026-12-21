"""Check public COUNT receipts without requiring a local copy of the benchmark."""

import argparse
from collections import Counter
import json
from pathlib import Path

from audit_pack import STORE, sha, uint
from factor_diagnostic import EMPTY, arms, checked_rows, encoded
from factor_fixtures import fixtures, graph
from factor_panel import LIMITS, MEMORY, MODES, SCRATCH, SOURCE, WORK
from factor_scope import MANIFEST, RECEIPTS, STRATA, census, digest, require
from run import TRIPLES, unique_object

# Every occurrence of a posting incurs one seek per distinct key and a
# terminal seek. Repeated roots count again at each source, corrections once.
# The joined base needs a separate 1025-seek scan before its corrections.
EXTRA = {
    "sparse": (33, 16, 16),
    "inverse": (17, 8, 8),
    "dense": (1025, 1024, 1024),
    "outside": (1025, 1024, 0),
    "spike": (2, 1, 1),
    "shared_domain": (50, 24, 16),
    "repeat": (66, 32, 16),
    "failed_owner": (50, 24, 8),
    "binary_base": (33, 16, 16),
    "joined_base": (1058, 16, 16),
    "product": (1025, 0, 0),
    "optional_product": (33, 16, 16),
}


def synthetic(panel):
    cases = panel["cases"]
    jobs = [(f.name, f.query(), f.count) for f in fixtures()]
    require(set(cases) == set(EXTRA) == {k for k, _, _ in jobs})
    require(panel["cohort"] == digest(b"".join(sorted(bytes.fromhex(digest(q)) for _, q, _ in jobs))))
    for mode in MODES:
        rows = [cases[k]["modes"][mode] for k, _, _ in jobs]
        checked_rows(mode, jobs, rows)
        require(digest(encoded(rows)) == panel["inputs"][mode])
        for f, row in zip(fixtures(), rows, strict=True):
            require(cases[f.name]["count"] == f.count and row["status"] == "ok")
            if mode == "off":
                continue
            extra = (mode == "exceptions" and f.name != "product") or (mode == "auto" and f.auto_exceptions)
            plan = row["plan"]
            require(bool(plan) and plan["exceptions"] == int(extra))
            observed = tuple(plan[key] for key in ("seeks", "repeated", "corrections"))
            require(observed == (EXTRA[f.name] if extra else (1025, 0, 0)))
            # The group, extension and projection each account for a scalar row.
            require(row["memory"] == dict.fromkeys(MEMORY, 0) |
                    dict(peak_reserved_bytes=plan["descriptor_bytes"], materialized_rows=3))


def totals(group):
    n = group["assigned"]
    for mode, stats in group["modes"].items():
        require(stats["assigned"] == sum(stats["outcomes"].values()) == n)
        require(all(uint(count, 1) for count in stats["outcomes"].values()))
        require((stats["recorded"] == 0) == (stats["largest_peak"] is None))
        if stats["recorded"]:
            require(uint(stats["largest_peak"]) and stats["largest_peak"] <= LIMITS["memory_mb"] << 20)
        require(0 <= stats["with_exceptions"] <= stats["traced"] <= n)
        require(stats["outcomes"].get("ok", 0) <= stats["recorded"] <= n)
        require(0 <= group["checked_rows"][mode] <= group["expected_rows"])
        require(set(stats["ledger_sums"]) == set(MEMORY) and set(stats["work"]) == set(WORK))
        require(all(uint(value) for value in [*stats["ledger_sums"].values(), *stats["work"].values()]))
        if mode == "off":
            require(stats["traced"] == 0)
        else:
            before, after = Counter(), Counter()
            for change, count in group["transitions"][mode].items():
                require(uint(count, 1))
                left, right = change.split(" to ")
                before[left] += count
                after[right] += count
            require(before == group["modes"]["off"]["outcomes"] and after == stats["outcomes"])


def mirrors(panel, groups):
    require(panel["prior"] == RECEIPTS and panel["cohort"] == groups["screen"]["mirrors"])
    require(panel["source"] == dict(triples=TRIPLES, manifest=STORE))
    require(set(panel["by_shape"]) == set(STRATA))
    part = list(panel["by_shape"].values())
    for name, group in [("screen", panel["all"]), *((f"screen-{k}", v) for k, v in panel["by_shape"].items())]:
        require(group["assigned"] == groups[name]["assigned"])
        require(group["expected_rows"] == groups[name]["known_rows"])
        require(set(group["modes"]) == set(MODES))
        totals(group)
    for mode, total in panel["all"]["modes"].items():
        sections = [s["modes"][mode] for s in part]
        for key in ("assigned", "recorded", "traced", "with_exceptions"):
            require(total[key] == sum(section[key] for section in sections))
        for key in ("outcomes", "ledger_sums", "work"):
            require(Counter(total[key]) == sum((Counter(section[key]) for section in sections), Counter()))
        require(total["largest_peak"] == max((section["largest_peak"] for section in sections
                                             if section["largest_peak"] is not None), default=None))
        require(panel["all"]["checked_rows"][mode] == sum(s["checked_rows"][mode] for s in part))
        if mode != "off":
            split = sum((Counter(s["transitions"][mode]) for s in part), Counter())
            require(split == panel["all"]["transitions"][mode])


def probe_pairs(folder, panel):
    """Post-hoc work decomposition from all three serialized candidate ledgers."""
    def load(mode):
        rows = json.loads((folder / f"{mode}.json").read_bytes(), object_pairs_hook=unique_object)
        require(digest(encoded(rows)) == panel["inputs"][mode])
        require(len(rows) == panel["all"]["assigned"])
        return rows

    rows = {mode: load(mode) for mode in MODES[1:]}
    for same in zip(*rows.values(), strict=True):
        require(all(r["status"] == "ok" and r["plan"] for r in same))
        require(len({(r["query"], r["typed"], r["body"]) for r in same}) == 1)
    work = {k: [r["plan"]["counts"] + r["plan"]["seeks"] for r in v] for k, v in rows.items()}

    def compare(challenger):
        differences = [x - y for x, y in zip(work[challenger], work["direct"], strict=True)]
        return dict(fewer=sum(n < 0 for n in differences), equal=differences.count(0),
                    more=sum(n > 0 for n in differences), saved=-sum(min(n, 0) for n in differences),
                    added=sum(max(n, 0) for n in differences))

    best = sum(min(d, e) for d, e in zip(work["direct"], work["exceptions"], strict=True))
    return dict(inputs=panel["inputs"], per_query_forced_minimum=best,
                compared_to_direct={k: compare(k) for k in ("exceptions", "auto")})


def check_work(work, panel):
    require(work["inputs"] == panel["inputs"])
    n = panel["all"]["assigned"]
    totals_by_arm = panel["all"]["modes"]
    require(all(totals_by_arm[arm]["outcomes"] == {"ok": n} for arm in MODES[1:]))
    charges = {k: s["work"]["counts"] + s["work"]["seeks"] for k, s in totals_by_arm.items()}
    pairs = work["compared_to_direct"]
    require(set(pairs) == {"exceptions", "auto"})
    for name, summary in pairs.items():
        require(all(uint(v) for v in summary.values()))
        require(summary["fewer"] + summary["equal"] + summary["more"] == n)
        require(charges[name] == charges["direct"] - summary["saved"] + summary["added"])
    require(work["per_query_forced_minimum"] == charges["direct"] - pairs["exceptions"]["saved"])


def verify(directory, root=None, private=None):
    def load(name):
        return json.loads((directory / f"{name}.json").read_bytes(), object_pairs_hook=unique_object)

    scope = load("scope")
    require(scope["manifest"] == MANIFEST and scope["reports"] == RECEIPTS)
    if root:
        require(census(root, directory.parent / "vldb-wave75") == scope)
    groups = scope["groups"]
    for group in groups.values():
        require(group["assigned"] == sum(group["statuses"].values()))
        require(group["failed"] == sum(group["jena_on_failures"].values()))
        require(group["known_answers"] + group["failed"] == group["assigned"])
    native = load("shapes")
    constructed = load("fixtures")
    selected = load("mirrors")
    for name, panel in [("shapes", native), ("fixtures", constructed), ("mirrors", selected)]:
        require(panel["panel"] == name and set(panel["inputs"]) == set(arms(name)))
        require(panel["limits"] == LIMITS and panel["scratch_limit"] == SCRATCH and panel["rayon"] == 1)
        require(panel["worker"] == native["worker"] and panel["worker"]["revision"] == SOURCE)
        require(sha(panel["worker"]["sha256"]) and all(sha(d) for d in panel["inputs"].values()))
    require(native["manifest"] == selected["manifest"] == MANIFEST)
    require(native["source"]["graph"] == digest(EMPTY))
    require(constructed["source"]["graph"] == digest(b"".join(graph())))
    accepted = groups["eligible"]["assigned"]
    population = groups["multiple_bgps"]["assigned"] + groups["opts"]["assigned"]
    require(native["direct"]["outcomes"] == {"ok": population} and native["direct"]["traced"] == accepted)
    require(native["confusion"] == {"eligible to accepted": accepted, "other to ordinary": population - accepted})
    synthetic(constructed)
    mirrors(selected, groups)
    work = load("work")
    check_work(work, selected)
    if private:
        require(probe_pairs(private, selected) == work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--pinned", type=Path, help="also regenerate the static scope from pinned inputs")
    parser.add_argument("--private", type=Path, help="recreate paired probe comparisons from the mirrors folder")
    parser.add_argument("--derive-work", action="store_true", help="write a new paired comparison before verification")
    args = parser.parse_args()
    if args.derive_work:
        require(args.private is not None)
        report = json.loads((args.directory / "mirrors.json").read_bytes(), object_pairs_hook=unique_object)
        comparison = probe_pairs(args.private, report)
        with (args.directory / "work.json").open("xb") as handle:
            handle.write(encoded(comparison))
    verify(args.directory, args.pinned, args.private)
