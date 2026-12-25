"""Join ten complete WDBench schedules to written paths, lowered sites and CRJ observations."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import io
from pathlib import Path

from . import fresh_pair, full_logs, rescore_full, three_results, wd_paths
from .cardinality.volume_plan import PATHS
from .rescore import RESULTS
from audit_pack import encoded, ordered, parse, require
from corpus_pack import pinned, validate
from factor_scope import MANIFEST
from prepare import FILES, REVISION, digest

ROOT = Path(__file__).with_name("wd-funnel")
SITES_SHA = "4b2e073adbce2fba16ee803549a3bf899e547b35fd3fa204ec72692e338985bb"
ORIGINAL = (
    "full-crjmain-ids-base",
    "full-crj1-ids-meeting",
    "full-crjmain-http-base",
    "full-crj1-http-meeting",
)
STATUSES = ("verified_match", "timeout", "oom", "unsupported", "no_reference", "mismatch", "error")
REFUSALS = {"memory_limit", "oversized_rows", "oversized_bytes", "unsupported_bnode"}


def table(rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def written(source):
    raw = table(wd_paths.census(source)) if source else (ROOT / "sites.tsv").read_bytes()
    require(digest(raw) == SITES_SHA, "changed written path inventory")
    sites = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
    return raw, sites


def observer(prior):
    tag = fresh_pair.corpus.OBSERVER
    data = gzip.decompress((fresh_pair.EARLIER.parent / f"{tag}.json.gz").read_bytes())
    require(digest(data) == prior["packs_sha256"][tag], "changed observer")
    run = parse(data)
    validate(run, tag)
    seen = run["observations"]
    active = [key for key, batches in seen.items() if any(b["eligible"] for b in batches)]
    require(active == prior["observation"]["active"], "different active cases")
    return seen


def decisions(batches):
    for batch in batches:
        reason = batch["reason"]
        if batch["eligible"]:
            reason += "/" + ("^" if batch["inverse"] else "") + ("p+" if batch["plus"] else "p*")
        yield reason


def schedules(prior):
    for root, tags, pins in (
        (fresh_pair.EARLIER.parent, ORIGINAL, prior["packs_sha256"]),
        (fresh_pair.ROOT, fresh_pair.SWEEPS, fresh_pair.RECEIPTS),
    ):
        for tag in tags:
            path = root / f"{tag}.json.gz"
            require(digest(gzip.decompress(path.read_bytes())) == pins[tag], "changed CRJ receipt")
            yield tag, *full_logs.crj_run(path, tag, False)
    for arm, pin in three_results.OWNED.items():
        tag = f"owned1-full-owned-{arm}"
        path = three_results.ROOT / f"{tag}.json.gz"
        require(digest(path.read_bytes()) == pin, "changed owned receipt")
        yield tag, *full_logs.owned_run(path, tag, False)


def classify(attempt, score):
    """Only the existing independent bag scorer can admit a complete match."""
    raw = attempt.outcome
    if isinstance(raw, list):
        if attempt.case in score["mismatches"]:
            return "mismatch"
        if attempt.case in score["no_reference"]:
            return "no_reference"
        return "verified_match"
    if raw == "timeout":
        return raw
    if raw == "worker_oom":
        return "oom/" + raw
    return ("unsupported/" if raw in REFUSALS else "error/") + raw


def add_schedule(rows, tag, attempts, refs, identity):
    require([a.case for a in attempts] == list(rows), "missing, duplicate or reordered attempt")
    score = rescore_full.score(attempts, refs, identity)
    totals = dict.fromkeys(STATUSES, 0)
    for attempt in attempts:
        cell = classify(attempt, score)
        rows[attempt.case][tag] = cell
        totals[cell.split("/")[0]] += 1
    require(totals["verified_match"] == score["matched"]["queries"], "typed partition drift")
    by_family = defaultdict(Counter)
    for key, row in rows.items():
        by_family[key.split("/")[0]][row[tag]] += 1
    return dict(
        status=totals,
        families=by_family,
        incomplete=score["incomplete"],
        matched=score["matched_by_source"],
        count_disputes=score["count_only"]["disagree"],
    )


def paths(sites, rows):
    """Count occurrences and unique cases separately, including repeated paths within a case."""
    groups = defaultdict(list)
    for site in sites:
        groups[site["shape"]].append(site)
    output = []
    for shape, group in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        keys = {s["case"] for s in group}
        demand = Counter(s["demand"] for s in group)
        output.append(
            dict(
                shape=shape,
                sites=len(group),
                cases=len(keys),
                paths=sum(k.startswith("paths/") for k in keys),
                c2rpqs=sum(k.startswith("c2rpqs/") for k in keys),
                single_bound=demand["single_bound"],
                dual_bound=demand["dual_bound"],
                unbound=demand["unbound"],
                diagonal=demand["diagonal"],
                bound_variables=sum(s["prefix_product"] != "-" for s in group),
                prefix_products=sum(s["prefix_product"] in ("independent", "by_key") for s in group),
                anchor_products=sum(s["anchor_product"] == "1" for s in group),
                ids_base_matches=sum(rows[k][ORIGINAL[0]] == "verified_match" for k in keys),
                active_overlap=sum("eligible/" in rows[k]["observer"] for k in keys),
            )
        )
    return table(output)


def replay(source=None):
    prior = pinned(fresh_pair.EARLIER, fresh_pair.EARLIER_SHA)
    static = pinned(RESULTS / "crj-reference/static.json", prior["observation"]["static_sha256"])
    batches = observer(prior)
    order = [c.key for c in ordered("full")]
    require(
        static["manifest_sha256"] == MANIFEST and list(static["records"]) == order == list(batches),
        "different source or schedule",
    )
    raw, sites = written(source)
    counts = Counter(s["case"] for s in sites)
    require(list(counts) == PATHS, "different path intent order")
    refs, identity = rescore_full.references(fresh_pair.REFERENCE)
    rows = {}
    for key in order:
        ref = "blank_526" if key == rescore_full.BLANK else refs.get(key, ("-",))[0]
        rows[key] = dict(
            case=key,
            reference=ref,
            written=counts[key],
            lowered=",".join(static["records"][key]["sites"]) or "-",
            observer=",".join(decisions(batches[key])) or "-",
        )
    runs = {}
    for tag, info, attempts in schedules(prior):
        runs[tag] = dict(source=info["revision"], **add_schedule(rows, tag, attempts, refs, identity))
    products = {s["case"] for s in sites if s["prefix_product"] in ("independent", "by_key")}
    anchors = {s["case"] for s in sites if s["anchor_product"] == "1"}
    summary = dict(
        format="wdbench-funnel-v1",
        source=REVISION,
        files={k: h for k, (_, h) in FILES.items()},
        manifest_sha256=MANIFEST,
        sites_sha256=digest(raw),
        cases=len(rows),
        reference=Counter(r["reference"] for r in rows.values()),
        path_cases=len(counts),
        written=len(sites),
        demands=Counter(s["demand"] for s in sites),
        prefix_product=Counter(s["prefix_product"] for s in sites),
        prefix_product_cases=len(products),
        anchor_cases=len(anchors),
        factorized_cases=len(products | anchors),
        lowered=Counter(site for r in static["records"].values() for site in r["sites"]),
        observer=Counter(d for events in batches.values() for d in decisions(events)),
        observed_cases=sum(bool(events) for events in batches.values()),
        runs=runs,
    )
    return {
        "sites.tsv": raw,
        "intents.tsv": table(list(rows.values())),
        "shapes.tsv": paths(sites, rows),
        "summary.json": encoded(summary),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="pinned WDBench checkout with Queries/")
    cli.add_argument("--output", type=Path, help="write a fresh directory, otherwise verify published files")
    args = cli.parse_args()
    files = replay(args.source)
    if args.output:
        args.output.mkdir()
    for name, payload in files.items():
        if args.output:
            (args.output / name).write_bytes(payload)
        else:
            require((ROOT / name).read_bytes() == payload, f"changed {name}")
    print("Replayed ten separate 2,658-intent schedules and reconciled 1,308 written path sites")
