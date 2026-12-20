#!/usr/bin/env python3
"""Replay deferred closing events against the ten frozen HDT bags and prefix cuts."""
import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "results"
sys.path[:0] = [str(HERE.parents[2]), str(HERE.parent / "wdbench")]
from bench.vldb.crj.prefixes import capture as prefix
from bench.vldb.crj.prefixes.report import report as verify_cuts
from audit_pack import encoded, parse, require, same, sha, uint
from prepare import digest
from run import check_body, session


ARMS = ("meeting", "defer-forward", "defer-reverse", "defer-reuse", "defer-degree", "paired", "defer-direct")
FENCES = ("meeting", "defer-forward", "defer-reverse", "fence-free-forward",
          "fence-free-reverse", "fence-degree-forward", "fence-degree-reverse")
EXTRA = ("fence_free", "fence_degree", "fence_counts", "max_lag")
ORDER = tuple(f"c2rpqs/{k}" for k in (234, 129, 133, 125, 126, 143, 124, 132, 127, 123))
PINNED = {
    "crj-reference/independent-v1.json": "8137214ea35e989659e3e8205b624ed244a4c79a59ebe356b948a3cf1a8b81da",
    "crj-prefixes/original.jsonl": "8db28cf070ca550984cce5d6cbd4d4a1b0d7616eff8bc7478697cb8017936ba5",
    "crj-prefixes/expanded.jsonl": "700fb6ff0ca7775b7d5f890a86934faba9bcbf1c66756df519a71345d907822c",
    "crj-prefixes/report.json": "e2a890354bd1ec404516e60f67ea3908decc75dcf91c8ac59a4d070c4012b161",
}
LIMITS = dict(timeout=60, grace=2, startup_timeout=200, cache_mb=1024, memory_mb=1024,
              max_bytes=536870912, max_rows=1000000, expected_triples=1253567798)
SETTINGS = dict(protocol="crj-deferred-ids-v1", manifest_sha256=prefix.MANIFEST, rayon_num_threads=2,
                limits=LIMITS, references=PINNED)
FENCE_SETTINGS = dict(SETTINGS, protocol="crj-fence-ids-v1")
DEMAND = ("rows", "sources", "targets", "pairs")
WORK = ("events", "edges", "seeks", "rounds", "counts", "deferred", "repaid")
BATCH = set("v strategy eligible reason plus inverse predicate_known scheduler_ns fallback probe_ns "
            "peak_bytes pruned_edges gap_hits walk_hits trace_omitted".split()) | set(DEMAND + WORK)


def references():
    root = RESULTS / "crj-prefixes"
    for name, expected in PINNED.items():
        require(digest((RESULTS / name).read_bytes()) == expected, "prior reference changed")
    require(same(verify_cuts(root), parse((root / "report.json").read_bytes())), "prefix report drift")
    cuts = {}
    for build in prefix.BUILDS:
        _, *rows = map(parse, (root / f"{build}.jsonl").read_bytes().splitlines())
        for row in rows:
            if not row["trace_omitted"]:
                cuts[row["strategy"], row["id"]] = row
    answers = prefix.reference()["answers"]
    require(set(ORDER) == answers.keys(), "different HDT cohort")
    return answers, cuts


def eager(arm):
    return "paired" if arm in ("paired", "defer-direct") else "meeting"


def fields(value, expected):
    require(isinstance(value, dict) and value.keys() == set(expected), "unexpected record fields")


def project(batch, arm, key, active):
    deferred = arm != eager(arm)
    extras = EXTRA if arm.startswith("fence-") else ()
    fields(batch, BATCH.union(extras) if deferred else BATCH - {"deferred", "repaid"})
    expected = dict(v=1, strategy=arm, eligible=active, reason="eligible" if active else "fixed",
                    plus=key != ORDER[0], inverse=False, predicate_known=True, fallback=False,
                    pruned_edges=0, gap_hits=0, walk_hits=0, trace_omitted=False)
    require(same({k: batch[k] for k in expected}, expected), "unexpected dispatch")
    require(all(uint(batch[k]) for k in batch.keys() - expected.keys()), "negative or non-integral meter")
    if not active:
        require(batch["rows"] == 257 and all(batch[k] == 0 for k in batch.keys() - expected.keys() - {"rows"}),
                "fixed endpoint did work")
        return batch["rows"]
    return {k: batch.get(k, 0) for k in DEMAND + WORK + extras}


def samples(arm, attempts, dispatch):
    rows = [parse(line) for line in attempts.splitlines()]
    require([r["id"] for r in rows] == list(ORDER), "missing or reordered query")
    require(same([parse(line) for line in dispatch.splitlines()], [b for r in rows for b in r["batches"]]),
            "dispatch receipt disagreement")
    for row in rows:
        fields(row, "status ids_ns id_rows wall_ns start typed id batches".split())
        require(row["status"] == "ok" and same(row["start"], 1) and same(row["id_rows"], row["typed"][0])
                and uint(row["ids_ns"]) and uint(row["wall_ns"]), "failed, partial or restarted attempt")
        key = row["id"]
        active, *other = row["batches"]
        require(len(other) == int(key == "c2rpqs/125"), "missing or extra dispatch")
        yield dict(id=key, typed=row["typed"], work=project(active, arm, key, True),
                   fixed_rows=[project(batch, arm, key, False) for batch in other])


def check_fence(arm, work, baseline_counts=0):
    free, degree, counted, lag = (work[k] for k in EXTRA)
    require(work["counts"] == baseline_counts + counted and free + degree <= work["rounds"], "fence cost")
    require(bool(lag) == bool(work["deferred"]) and lag <= work["deferred"], "fence lag")
    require(not degree or counted, "no degree probe")
    if arm.startswith("fence-free-"):
        require(lag <= 2 and not degree and not counted, "free fence budget")
    roots = work["targets"] if arm.endswith("forward") else work["sources"]
    require(work["deferred"] - work["repaid"] <= roots * lag, "terminal fence debt")


def nested(records):
    for direction in ("forward", "reverse"):
        bit, free, degree = [records[a + direction] for a in ("defer-", "fence-free-", "fence-degree-")]
        for k in ("events", "edges", "seeks"):
            require(bit[k] >= free[k] >= degree[k], "non-nested physical work")


def check_work(arm, work, prior):
    fence = arm.startswith("fence-")
    fields(work, DEMAND + WORK + (EXTRA if fence else ()))
    require(all(map(uint, work.values())), "invalid work counter")
    require(all(work[k] == prior[k] for k in DEMAND + ("rounds",)), "demand shape or logical work drift")
    n, edges, seeks, rounds, counts, deferred, repaid = (work[k] for k in WORK)
    unpaid = deferred - repaid
    require(seeks == n and edges <= n and 0 <= prior["edges"] - edges <= unpaid, "physical prefix drift")
    require(0 <= unpaid and deferred <= (rounds if fence else min(work["pairs"], rounds)) and n + unpaid == rounds * 2,
            "invalid closing event balance")
    require(arm != eager(arm) or not deferred, "eager arm cannot defer")
    cap = work["sources"] + work["targets"] - 1
    if arm == "defer-reverse":
        cap = work["sources"]
    if arm in ("defer-forward", "defer-direct"):
        cap = work["targets"]
    if fence:
        check_fence(arm, work)
    else:
        require(unpaid <= cap, "impossible terminal debt")
    if arm == "defer-degree":
        require(counts % 2 == 0 and deferred <= counts // 2 <= min(work["pairs"], rounds), "degree probes")
    elif not fence:
        require(counts == 0, "unreported degree policy")
    opt = prior["bound"]["lower"]
    require(opt <= n <= 2 * opt - unpaid, "inconsistent with prior prefix optimum")
    return dict(events=n, saved=unpaid, edges_saved=prior["edges"] - edges, counts=counts, prior_opt=opt,
                ratio=str(Fraction(n, opt)))


def summarize(arm, receipts, answers, cuts):
    fields(receipts, ("attempts_sha256", "dispatch_sha256", "rows"))
    rows = receipts["rows"]
    require(sha(receipts["attempts_sha256"]) and sha(receipts["dispatch_sha256"]), "missing receipt identity")
    require([r["id"] for r in rows] == list(ORDER), "missing or reordered attempt")
    by_query = {}
    for row in rows:
        fields(row, ("id", "typed", "work", "fixed_rows"))
        key = row["id"]
        require(same(row["typed"], answers[key]), "HDT mismatch")
        require(same(row["fixed_rows"], [257] if key == "c2rpqs/125" else []), "ineligible dispatch")
        by_query[key] = check_work(arm, row["work"], cuts[eager(arm), key])
    totals = {k: sum(r["work"][k] for r in rows) for k in ("rows", "pairs") + WORK}
    if arm.startswith("fence-"):
        totals.update({k: sum(r["work"][k] for r in rows) for k in EXTRA[:-1]})
        totals["max_lag"] = max(r["work"]["max_lag"] for r in rows)
    opt = sum(r["prior_opt"] for r in by_query.values())
    saved = totals["deferred"] - totals["repaid"]
    return dict(eager=eager(arm), matches=len(rows), typed_rows=sum(r["typed"][0] for r in rows),
                **totals, saved=saved, saved_excluding_large=saved - by_query[prefix.LARGE]["saved"],
                prior_opt=opt, ratio=str(Fraction(totals["events"], opt)), by_query=by_query)


def report(ledger, fences=False):
    fields(ledger, ("settings", "worker_sha256", "arms"))
    arms, expected = (FENCES, FENCE_SETTINGS) if fences else (ARMS, SETTINGS)
    require(same(ledger["settings"], expected) and sha(ledger["worker_sha256"]), "protocol drift")
    fields(ledger["arms"], arms)
    answers, cuts = references()
    policies = {arm: summarize(arm, ledger["arms"][arm], answers, cuts) for arm in arms}
    if fences:
        for i in range(len(ORDER)):
            nested({arm: ledger["arms"][arm]["rows"][i]["work"] for arm in arms})
    return dict(ledger_sha256=digest(encoded(ledger)), policies=policies)


def collect(args, cases, arm, attempts, dispatch):
    dispatch.touch(exist_ok=False)
    config = argparse.Namespace(**LIMITS, store=args.store, crj=arm, dispatch_path=dispatch)
    with attempts.open("x") as out, dispatch.open() as log, session("ids", args.binary, config) as worker:
        for key in ORDER:
            c = cases[key]
            row, body = worker.ask(c.query)
            if body is not None:
                row.update(check_body(body, c.variables, config.max_rows, row.get("id_rows")))
            del body
            row.update(id=key, batches=[parse(line) for line in log.readlines()])
            print(json.dumps(row), file=out, flush=True)


def pack(args):
    # cohort() pins the store manifest and all ten query file hashes.
    cases = {c.key: c for c in prefix.cohort(args.source, args.store, "original")}
    arms, settings, tag = (FENCES, FENCE_SETTINGS, "fence1") if args.fences else (ARMS, SETTINGS, "debt1")
    ledger = dict(settings=settings, worker_sha256=digest(args.binary.read_bytes()), arms={})
    if args.command == "capture":
        args.private.mkdir(mode=0o700)
        os.environ["RAYON_NUM_THREADS"] = str(SETTINGS["rayon_num_threads"])
    for arm in arms:
        attempts, dispatch = (args.private / f"{name}-{tag}-{arm}.jsonl" for name in ("probe", "debug"))
        if args.command == "capture":
            collect(args, cases, arm, attempts, dispatch)
        a, d = attempts.read_bytes(), dispatch.read_bytes()
        ledger["arms"][arm] = dict(attempts_sha256=digest(a), dispatch_sha256=digest(d),
                                   rows=list(samples(arm, a, d)))
    report(ledger, args.fences)
    return ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fences", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("pack", "capture"):
        p = sub.add_parser(cmd)
        for key in ("source", "store", "binary", "private"):
            p.add_argument(f"--{key}", type=Path, required=True)
    p = sub.add_parser("report")
    p.add_argument("ledger", type=Path)
    p.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.command != "report":
        sys.stdout.buffer.write(encoded(pack(args)))
        return
    raw = args.ledger.read_bytes()
    ledger = parse(raw)
    require(raw == encoded(ledger), "noncanonical ledger")
    output = encoded(report(ledger, args.fences))
    if args.verify:
        require(output == args.verify.read_bytes(), "report mismatch")
    else:
        sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
