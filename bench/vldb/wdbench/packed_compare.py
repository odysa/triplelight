#!/usr/bin/env python3
"""Check a compressed dispatch diagnostic against a WDBench Jena pack offline."""

import argparse
import json
from pathlib import Path

import audit
import audit_pack as evidence
from audit_pack import encoded, parse, require
from packed_dispatch import ACCESS, ARMS, shape
from prepare import cases, digest, manifest
from run import ISOLATED_BNODES, TRIPLES, graph

EVENTS = {"fetch.exact", "fetch.twice", "fetch.quad", "fetch.requested", "fetch.payload", "fetch.contiguous",
          "fetch.calls", "fetch.fetched", "fetch.allowance", "directory.restart", "directory.resume", "directory.gallop", "directory.words", "directory.comparisons",
          "coverage.targets", "coverage.reused", "filter.progressive", "multi.progressive",
          "frames.replays", "filter.carry", "multi.carry", "scratch.local", "scratch.borrowed", "scratch.declined",
          "multi.window", "multi.feedback", "multi.adaptive", "multi.rounds", "multi.changes", "multi.resident",
          "seed.diagonal-empty", "seed.pair", "seed.chain", "seed.attempt", "seed.packed-seed", "seed.plain-seed", "seed.declined",
          "tail.build", "tail.hit", "tail.dense", "tail.sparse", "frames.direct", "frames.osp",
          "frames.gap", "frames.target", "frames.visits", "filter.fence", "filter.sweep", "filter.target"}
EVENTS.update({"access." + key for key in ACCESS})
EVENTS.update(("unary.calls", "unary.rows", "gap_mask.rows", "gap_mask.anchors"))
EVENTS.update(f"gap_mask.width{width}" for width in range(1, 5))
PROTOCOL = dict(format="wdbench-dispatch-v1", graph=evidence.DERIVED,
                query_manifest_sha256=evidence.SUPPORT["full_manifest_sha256"],
                base_sha256=evidence.STORE, limits=evidence.LIMITS, stats=False,
                cache_mib=1024, memory_mib=1024, rayon_num_threads=2, cgroup=False,
                layout="adaptive", source="all", blank_node_check=ISOLATED_BNODES)


def check_population(receipt, population):
    full = manifest(population, "full")
    require(digest(encoded(full)) == evidence.SUPPORT["full_manifest_sha256"], "unknown query corpus")
    cohort = receipt["cohort"]
    require(cohort in ("all", "pairs", "single", "multi"), "invalid cohort")
    selected = [c for c in population if cohort == "all" or shape(c) == cohort
                or (cohort == "pairs" and shape(c) in ("single", "multi"))]
    expected = {**manifest(selected, "full"), **graph(False), **evidence.LIMITS,
                "expected_triples": TRIPLES, "manifest_sha256": evidence.STORE,
                "blank_node_check": ISOLATED_BNODES, "selected": len(selected),
                "population": len(population), "stats": False, "cache_mib": 1024,
                "memory_mib": 1024, "rayon_num_threads": 2}
    require(all(evidence.same(receipt[k], v) for k, v in expected.items()), "receipt identity or budget")
    require(receipt["layout"] == "adaptive" and receipt["source"] == "all", "unexpected projection setting")
    require(list(receipt["binaries"]) in (["http"], ["ids"], ["http", "ids"])
            and all(evidence.sha(v) for v in receipt["binaries"].values()), "worker digests")
    require(next(iter(receipt["flags"]), None) == "off" and all(
        key in ARMS and value == dict(seed=ARMS[key][0], tail=ARMS[key][1])
        for key, value in receipt["flags"].items()), "invalid ablations")
    return {c.key: shape(c) for c in selected}


def checked_outcomes(rows, shapes):
    require([row["case"] for row in rows] == list(shapes), "missing, duplicate or out-of-order cases")
    outcomes = {}
    for row in rows:
        key = row["case"]
        require(row["shape"] == shapes[key], "case shape")
        require(row["events"].keys() <= EVENTS and all(evidence.uint(n) for n in row["events"].values()),
                "invalid dispatch event")
        if row["status"] == "ok":
            value = row["typed"]
            require(isinstance(value, list) and len(value) == 2 and evidence.uint(value[0])
                    and value[0] <= evidence.LIMITS["max_rows"] and evidence.sha(value[1])
                    and row.get("id_rows", value[0]) == value[0], "invalid typed result")
        else:
            require(row["status"] in evidence.FAILURES and "typed" not in row, "invalid failure")
            value = row["status"]
        outcomes[key] = value
    return outcomes


def export(args):
    """Construct an allowlisted portable projection. No query, answer body, error message or timing."""
    meta = (args.dispatch / "receipt.json").read_bytes()
    receipt = parse(meta)
    shapes = check_population(receipt, cases(args.source, "full"))
    ledger = (args.dispatch / "samples.jsonl").read_bytes()
    require(ledger.endswith(b"\n"), "incomplete ledger")
    rows = [parse(line) for line in ledger.splitlines()]
    arms = [(mode, arm) for mode in receipt["binaries"] for arm in receipt["flags"]]
    require([(r["mode"], r["arm"]) for r in rows] == [a for a in arms for _ in shapes],
            "wrong arm or ledger length")
    public = dict(**PROTOCOL, samples_sha256=digest(ledger), receipt_sha256=digest(meta),
                  binaries=receipt["binaries"], arms=list(receipt["flags"]), cohort=receipt["cohort"],
                  filter_mode=receipt.get("filter_mode", "off"), shapes=shapes, attempts={})
    for flag in ("order", "multi", "borrow", "search", "fetch"):
        if flag in receipt:
            public[flag] = receipt[flag]
    for i, (mode, arm) in enumerate(arms):
        samples = rows[i * len(shapes):(i + 1) * len(shapes)]
        outcomes = checked_outcomes(samples, shapes)
        public["attempts"][f"{mode}.{arm}"] = [
            [outcomes[r["case"]], r["start"], r["events"], r.get("id_rows")] for r in samples]
    return public


def validate(public):
    require(public.keys() - {"order", "multi", "borrow", "search", "fetch"} == {*PROTOCOL, "samples_sha256", "receipt_sha256", "binaries", "arms",
                              "cohort", "filter_mode", "shapes", "attempts"}
            and all(evidence.same(public[k], v) for k, v in PROTOCOL.items()), "unexpected protocol")
    require(public["filter_mode"] in ("off", "fence", "sweep", "carry", "progressive", "target", "adaptive", "hybrid"), "filter choice")
    require(public.get("order", "off") in ("off", "guarded", "pair"), "order choice")
    require(public.get("multi", "off") in ("off", "window", "feedback", "carry", "progressive", "adaptive"), "multi choice")
    require(public.get("search", "restart") in ("restart", "resume", "gallop"), "directory search")
    require(public.get("fetch", "off") in ("off", "exact", "twice", "quad"), "read grouping")
    require(type(public.get("borrow", False)) is bool, "invalid loan control")
    binaries, arms = public["binaries"], public["arms"]
    require(list(binaries) in (["http"], ["ids"], ["http", "ids"])
            and all(evidence.sha(v) for v in [*binaries.values(), public["samples_sha256"],
                                              public["receipt_sha256"]]), "file digests")
    require(arms and arms[0] == "off" and set(arms) <= ARMS.keys() and len(set(arms)) == len(arms)
            and list(public["attempts"]) == [f"{m}.{a}" for m in binaries for a in arms], "dispatch arms")
    shapes, cohort = public["shapes"], public["cohort"]
    keys = [case.key for case in evidence.ordered("full")]
    allowed = {"single": {"single"}, "multi": {"multi"}, "pairs": {"single", "multi"},
               "all": {"single", "multi", "no_pair", "other"}}
    require(cohort in allowed and shapes and set(shapes.values()) <= allowed[cohort]
            and list(shapes) == [k for k in keys if k in shapes]
            and (cohort != "all" or list(shapes) == keys), "case order or scope")


def unpack(entries, shapes, http):
    rows = []
    previous = 0
    for (key, label), (outcome, worker, hits, count) in zip(shapes.items(), entries, strict=True):
        require(evidence.uint(worker, 1) and previous <= worker <= previous + 1, "worker segment")
        previous = worker
        row = dict(case=key, shape=label, events=hits, status=audit.status(outcome))
        if isinstance(outcome, list):
            row["typed"] = outcome
        if count is not None:
            require(not http and evidence.uint(count), "unexpected ID count")
            row["id_rows"] = count
        rows.append(row)
    return rows


def compare(args):
    source = args.reference.read_bytes()
    pack = parse(source)
    evidence.validate(pack)
    require(pack["suite"] == "full" and list(pack["modes"]) == ["jena"], "need full Jena pack")
    jena = pack["modes"]["jena"]["outcomes"]
    public = export(args) if args.source else parse(args.dispatch.read_bytes())
    validate(public)
    shapes = public["shapes"]
    scope = args.scope.read_bytes()
    groups = audit.groups(list(shapes), audit.dimensions(parse(scope)))
    result = dict(reference_sha256=digest(source), scope_sha256=digest(scope),
                  samples_sha256=public["samples_sha256"], receipt_sha256=public["receipt_sha256"],
                  reference_graph=pack["graph"], diagnostic_graph=public["graph"],
                  cross_variant=pack["graph"] != public["graph"], results={})
    for key, entries in public["attempts"].items():
        samples = unpack(entries, shapes, key.startswith("http."))
        trial = checked_outcomes(samples, shapes)
        subsets = dict(all=groups["all"], covered=groups["mapping_insensitive"], unknown=groups["mapping_unknown"])
        for category in ("single", "multi"):
            subsets[category] = [k for k, s in shapes.items() if s == category]
        subsets["packed_seed"] = [r["case"] for r in samples if r["events"].get("seed.packed-seed")]
        subsets["single_project"] = [r["case"] for r in samples if r["shape"] == "single"
                                     and any(k.startswith(("tail.", "filter.", "multi.")) for k in r["events"])]
        joined = {name: audit.join(jena, trial, keys) for name, keys in subsets.items()}
        # Preserve which side was incomplete, including the two-sided failures.
        joined["unpaired"] = {k: [audit.status(jena[k]), audit.status(trial[k])] for k in trial
                              if audit.status(jena[k]) != "ok" or audit.status(trial[k]) != "ok"}
        result["results"][key] = joined
    if args.export:
        # The private receipt must pass every check before any data leave it.
        require(args.source is not None, "export requires the private source")
        with args.export.open("x") as out:
            out.write(json.dumps(public, separators=(",", ":")) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", help="private source, omit for published replay")
    parser.add_argument("dispatch", type=Path, help="private dispatch directory or portable diagnostic file")
    parser.add_argument("--export", type=Path, help="save validated, timing-free diagnostic evidence")
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scope", type=Path,
                        default=Path(__file__).resolve().parents[2] / "results/vldb-wave68/scope.json")
    args = parser.parse_args()
    result = compare(args)
    # Save every mismatch before returning an error.
    with args.output.open("xb") as out:
        out.write(encoded(result))
    if any(group["all"]["counts"]["mismatch"] for group in result["results"].values()):
        raise SystemExit("typed mismatches recorded")


if __name__ == "__main__":
    main()
