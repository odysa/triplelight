"""Recheck the original 47 mandatory-root COUNT mirrors on all sixteen source and consumer choices."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from audit_pack import STORE, sha
from factor_compressed import LIVE_FIELDS, ROOT_FIELDS
from factor_compressed_cases import POLICIES, WITH_DEFER
from factor_compressed_receipts import confirmed, cross_order, cross_source, read, replay
from factor_compressed_trials import MODES, TIERS, capture, order, register, requests
from factor_compressed_verified import contract, distribution, pairs, panel
from factor_diagnostic import encoded, write
from factor_follow_verified import versus
from factor_hdt_capture import choose
from factor_hdt_verified import replies, worker_data
from factor_race_report import probes
from factor_scope import digest, mirror, require
from factor_verified import pressure
from run import TRIPLES

REVISION = "09689f67fdbb7281f0d06e391067beb90e9215e9"
HDT_PLAN = "9b2974ef16b6b600c6210547e81e1eadcc5c4e491f13d9395164ae16ae88ef80"
PRIOR = "81d0c1796269a9ec904744cb4ce268bac527e706e5d846a68df85d6e1c944369"


def assignment(jobs):
    return register(jobs, WITH_DEFER, REVISION)


def score(row, reference):
    """A result without independent evidence never becomes an independent success."""
    if reference["status"] != "ok":
        return "reference_" + reference["status"]
    if "number" not in row:
        return "worker_" + row["status"]
    return "match" if reference["count"] == row["number"] else "mismatch"


def direct_source(cursor, candidate):
    # Scalar direct predates emission of the live-key counters. The
    # forced cursor carries the same scalar probes plus those counters.
    a, b = cursor["logical"], candidate["logical"]
    base = {k: n for k, n in a.items() if k not in ROOT_FIELDS}
    if candidate["selection"] == "direct":
        require({k: n for k, n in base.items() if k not in LIVE_FIELDS} == b)
    else:
        cross_source(dict(cursor, logical=base), candidate)


def comparison(rows):
    """Pair only successful, equal typed counts under the same actual producer."""
    if not all(confirmed(r) for r in rows.values()):
        return "incomplete"
    if len({r["number"] for r in rows.values()}) != 1:
        return "disagreement"
    # 'direct' denotes the old baseline with the source switched off.
    sources = {r["selection"] for r in rows.values()} - {"direct"}
    if len(sources) > 1:
        return "different_source"
    direct, joined, late = (rows[name]["logical"] for name in ("direct", "joined", "defer"))
    compared = ("components", "joined", "live", "base_probes", "meetings",
                "repeated", "corrections", "sources", "aliases", "heads_bytes")
    require(all(joined[k] == late[k] for k in compared))
    if "joined" in direct:
        require(all(direct[k] == late[k] for k in LIVE_FIELDS))
    if not late["joined"]:
        require(not any(late[k] for k in ("point_reads", "initial_reads", "deferred_misses")))
        return "inactive"
    d, q = late["live"], late["sources"]
    require(late["initial_reads"] == (q // 2 if d else 0))
    require(late["deferred_misses"] == late["point_reads"] - late["point_hits"])
    require(late["point_reads"] <= q * d and late["credits"] == 0)
    require(late["counts"] == joined["counts"] + late["deferred_misses"])
    require(late["seeks"] + late["point_hits"] <= joined["seeks"])
    require(2 * probes(late) <= 3 * min(probes(joined), probes(direct)))
    require(2 * (probes(late) - late["base_probes"]) <= 3 * (probes(joined) - joined["base_probes"]))
    return "empty" if d == 0 else "checked"


def same_producer(jobs, lookup, policy):
    labels, totals, comparisons = Counter(), Counter(), Counter()
    ratios = []
    for job in jobs:
        rows = {m: lookup[job, f"{m}/{policy}"] for m in ("direct", "joined", "defer")}
        state = comparison(rows)
        labels[state] += 1
        if state not in ("checked", "empty"):
            continue
        values = {m: probes(row["logical"]) for m, row in rows.items()}
        values["fixed"] = min(values["direct"], values["joined"])
        totals.update(values)
        # Active arms pay at least one mandatory probe. Rounding up
        # avoids understating the largest ratio at the published scale.
        fixed = values["fixed"]
        require(fixed > 0)
        ratios.append((1_000_000 * values["defer"] + fixed - 1) // fixed)
        for name in ("fixed", "direct", "joined"):
            comparisons[f"{name}_{versus(values['defer'], values[name])}"] += 1
    require(sum(labels.values()) == len(jobs))
    return dict(outcomes=labels, scalar_probes=totals, comparison=comparisons,
                ratio_millionths=distribution(ratios))


def repeat(before, after):
    if not (confirmed(before) and confirmed(after)):
        return "incomplete"
    if before["number"] != after["number"]:
        return "disagreement"
    if before["selection"] != after["selection"]:
        return "source_changed"
    if before["logical"] != after["logical"]:
        return "probes_changed"
    if before["physical"] != after["physical"]:
        return "projection_changed"
    return "identical"


def group(jobs, lookup, references, old):
    pairs_by_source = {}
    for arm in WITH_DEFER:
        mode, policy = arm.split("/")
        base = "cursor" if mode == "direct" else "scalar"
        if policy != base:
            compare = direct_source if mode == "direct" else cross_source
            pairs_by_source[arm] = pairs(jobs, lookup, f"{mode}/{base}", arm, compare)
    worker_stats = {}
    for mode in WITH_DEFER:
        rows = [lookup[job, mode] for job in jobs]
        verified = Counter(score(r, references[job.query]) for r, job in zip(rows, jobs, strict=True))
        worker_stats[mode] = dict(panel(rows), independent=verified)
    earlier = {mode: Counter(repeat(old[j.query, mode], lookup[j, mode]) for j in jobs) for mode in MODES}
    agreement = Counter(contract({m: lookup[j, m] for m in WITH_DEFER}) for j in jobs)
    return dict(assigned=len(jobs), modes=worker_stats, agreement=agreement, prior=earlier, sources=pairs_by_source,
                eager={p: pairs(jobs, lookup, f"joined/{p}", f"follow/{p}", cross_order) for p in POLICIES},
                delayed={p: same_producer(jobs, lookup, p) for p in POLICIES})


def reduce(folder, jobs, checkout, receipts, prior, comparison_path, hdt):
    # Independent outputs enter only when scoring completed trials.
    earlier, ledger = worker_data(checkout, receipts, prior)
    require(digest(comparison_path.read_bytes()) == PRIOR)
    require(ledger == read(comparison_path)["receipts"])
    controls = list(choose(checkout, receipts))
    require(digest((hdt / "schedule.json").read_bytes()) == HDT_PLAN)
    answers, source = replies(hdt, controls)
    references = {mirror(q): answer for q, answer in answers.items()}
    require(set(references) == {j.query for j in jobs})
    frozen = assignment(jobs)
    require(read(folder / "schedule.json") == frozen)
    meta = read(folder / "complete.json")
    require(meta["source"] == dict(triples=TRIPLES, manifest=STORE))
    require(meta["worker"]["revision"] == REVISION and sha(meta["worker"]["sha256"]))
    lookup, records = {}, []
    for i, (_, mode, job) in enumerate(order(jobs, WITH_DEFER)):
        packet = read(folder / f"{i:03}.json")
        row = replay(folder / f"{i:03}", packet, mode, job)
        require((job, mode) not in lookup)
        records.append(row)
        lookup[job, mode] = row
    require(len(lookup) == frozen["attempts"] == 752)
    groups = {t: group([j for j in jobs if j.tier == t], lookup, references, earlier) for t in TIERS}
    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    return dict(frozen=frozen, worker=meta["worker"], archive=digest(encoded(files)),
                prior=PRIOR, independent=source, receipts=digest(encoded(records)),
                groups=groups, all=group(jobs, lookup, references, earlier))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "capture", "reduce"))
    for name in ("queries", "receipts", "output"):
        parser.add_argument(name, type=Path)
    for name in ("private", "worker", "store", "prior", "comparison", "hdt"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--stop", help="End of read-only slot in UTC, YYYY-MM-DDTHH:MM:SS")
    args = parser.parse_args()
    jobs = list(requests(args.queries, args.receipts))
    plan = assignment(jobs)
    if args.mode == "register":
        write(args.output, plan)
    elif args.mode == "reduce":
        result = reduce(args.private, jobs, args.queries, args.receipts, args.prior, args.comparison, args.hdt)
        write(args.output, result)
    else:
        require(args.output.read_bytes() == encoded(plan))
        stop = datetime.fromisoformat(args.stop).replace(tzinfo=timezone.utc).timestamp()
        require(pressure(args.private.parent, stop) is None)
        capture(args.private, jobs, plan, args.store, args.worker, stop, WITH_DEFER, REVISION)
