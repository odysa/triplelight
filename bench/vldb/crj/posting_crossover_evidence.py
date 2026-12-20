"""Redact the local posting probes, retaining attempt hashes, HDT bindings and work counts."""
import argparse
import os

import corpus_deferred as trial
from corpus_deferred import ORDER, RESULTS, digest, fields, parse, require, same, uint
from bench.vldb.crj.postings import dispatch

ORACLES = {
    "crj-posting-oracle/dispatch.json": "be70450d4eccd9a495a46d29cbb8e4eb2bb897e21999d64b2fd66ffa3c1c5d1a",
    "crj-posting-oracle/wdbench.jsonl": "9f8e6f8106298eff3478afd84b2fcbcff940c3729db6f69f8f48eae8c13e6be1",
    "crj-posting-oracle/mixed/dispatch.json": "b21a57830bdd21d5ac77b7d1bf8a765c37d76a78ab7b9026436875f8538c390f",
    "crj-posting-oracle/mixed/wdbench.jsonl": "0921af07e9029f76b180fedc864b95546d0957b652b5b4e2140260640165fdbf",
}
REVISIONS = {
    "union1": "06910e1b8f6d10d844ecebb07864936b1aea485f",
    "seal1": "5675efd5f0aa095d8cdb8232aca6d0aff013d036",
    "price1": "24c8d51d634c999d47ec6ba97911ae18f77c0809",
    "balance1": "8410c57193ff663b1d01ca26b9eb13a406cb7b08",
    "arena1": "f90406b85d73aa3e43271deec1dcd7bb2455f94f",
}
WORKERS = {
    "union1": "11ff7670c7e3f423a354e275d9789293847ec0ac15e5236e0dd6ea5c4f9773a5",
    "seal1": "4838572b356b0f676437cf10461f6b13af18f12ff0490f1f37b96394cc0daecc",
    "price1": "cae372cc99cd8936add5a068cf239ac753c3e6c29759924642fda9fe44a073bf",
    "balance1": "97f6db817d2fa8294ccd51ad7c0162969cb0f8f54e2352752d99e7a4eb82851b",
    "arena1": "8d018bcee5ccf5177d8fdfecc61c39de087dec5bfe7203e1e0036a697a049bb1",
}
MODELS = ("paired", "meeting")
ARMS = {
    "union1": dispatch.POLICIES,
    "seal1": tuple(f"{p}-{m}" for m in MODELS for p in ("union", "seal")),
    "price1": dispatch.WEIGHTED,
    "balance1": tuple(f"balanced-{m}" for m in MODELS),
    "arena1": ("union-paired", "arena-paired", "union-meeting", "arena-meeting",
               "seal-paired", "arena-seal-paired", "seal-meeting", "arena-seal-meeting"),
}
SETTINGS = dict(protocol="posting-crossover-v1", manifest_sha256=trial.prefix.MANIFEST,
                hdt_answers_sha256=trial.PINNED["crj-reference/independent-v1.json"], forecasts=ORACLES,
                rayon_num_threads=2, limits=trial.LIMITS)


def references():
    checked = RESULTS / "crj-reference/independent-v1.json"
    require(digest(checked.read_bytes()) == SETTINGS["hdt_answers_sha256"], "HDT evidence changed")
    for path, h in ORACLES.items():
        require(digest((RESULTS / path).read_bytes()) == h, "forecast evidence changed")
    frozen = {}
    for label, suffix in (("union1", ""), ("price1", "mixed")):
        folder = RESULTS / "crj-posting-oracle" / suffix
        receipt = parse((folder / "dispatch.json").read_bytes())
        forecasts = list(map(parse, (folder / "wdbench.jsonl").read_bytes().splitlines()))
        dispatch.validate(receipt, forecasts, label == "price1")
        require(receipt["revision"] == REVISIONS[label] and receipt["worker_sha256"] == WORKERS[label],
                "prior worker identity")
        frozen[label] = receipt
    return trial.prefix.reference()["answers"], frozen


def metrics(arm):
    names = dispatch.SHAPE + dispatch.CORE + dispatch.PROBES
    if arm not in MODELS:
        names += dispatch.SHARED
    if "seal-" in arm:
        names += ("sealed",)
    if arm.startswith(("weighted", "balanced-")):
        names += ("alpha", "dual", "funded")
    if arm.startswith("balanced-"):
        names += ("alpha_max",)
    return names


def project(batch, arm, key, active, names=None):
    expected = dict(v=1, strategy=arm, eligible=active, reason="eligible" if active else "fixed",
                    plus=key != ORDER[0], inverse=False, predicate_known=True, fallback=False,
                    pruned_edges=0, gap_hits=0, walk_hits=0, trace_omitted=False)
    names = metrics(arm) if names is None else names
    numbers = set(names) | {"probe_ns", "scheduler_ns"}
    fields(batch, expected.keys() | numbers)
    require(same({k: batch[k] for k in expected}, expected) and all(uint(batch[k]) for k in numbers),
            "unexpected dispatch or counter")
    if not active:
        require(batch["rows"] == 257 and all(batch[k] == 0 for k in numbers - {"rows", "alpha"})
                and batch.get("alpha") == active_price(arm), "invalid fixed endpoint")
    return {k: batch[k] for k in names}


def active_price(arm):
    if arm.startswith("weighted"):
        return int(arm.split("-")[0][8:])
    return 0 if arm.startswith("balanced-") else None


def redact(arm, attempts, log, *, order=ORDER, counters=None, fixed_counters=None):
    require(attempts.endswith(b"\n") and log.endswith(b"\n"), "partial record")
    rows = list(map(parse, attempts.splitlines()))
    require([r["id"] for r in rows] == list(order), "missing or reordered query")
    require(same([b for r in rows for b in r["batches"]], list(map(parse, log.splitlines()))),
            "unbound dispatch")
    projected = []
    for r in rows:
        fields(r, "status ids_ns id_rows wall_ns start typed id batches".split())
        require(r["status"] == "ok" and same(r["start"], 1) and same(r["id_rows"], r["typed"][0])
                and uint(r["ids_ns"], 1) and uint(r["wall_ns"], r["ids_ns"]), "partial or restarted attempt")
        active, *fixed = r["batches"]
        key = r["id"]
        require(len(fixed) == int(key == "c2rpqs/125"), "fixed endpoint count")
        for b in fixed:
            project(b, arm, key, False, fixed_counters)
        projected.append(dict(id=key, policy=arm, typed=r["typed"], **project(active, arm, key, True, counters)))
    return dict(attempts_sha256=digest(attempts), dispatch_sha256=digest(log), rows=projected)


def capture(args, *, settings=SETTINGS, groups=ARMS, project_run=redact):
    cases = {c.key: c for c in trial.prefix.cohort(args.source, args.store, "original")}
    fresh = args.command == "capture"
    if fresh:
        args.private.mkdir(mode=0o700)
        os.environ["RAYON_NUM_THREADS"] = str(settings["rayon_num_threads"])
    receipt = dict(settings=settings, original=not fresh, binary_sha256={}, runs={})
    for label, arms in groups.items():
        worker = args.workers / f"ids-{label}"
        before = digest(worker.read_bytes())
        receipt["binary_sha256"][label] = before
        data = receipt["runs"][label] = {}
        for arm in arms:
            attempts, log = [args.private / f"{stem}-{label}-{arm}.jsonl" for stem in ("probe", "debug")]
            if fresh:
                trial.collect(argparse.Namespace(binary=worker, store=args.store), cases, arm, attempts, log)
            data[arm] = project_run(arm, attempts.read_bytes(), log.read_bytes())
        require(before == digest(worker.read_bytes()), "binary changed")
    require(digest((args.store / "MANIFEST").read_bytes()) == trial.prefix.MANIFEST, "store changed")
    return receipt
