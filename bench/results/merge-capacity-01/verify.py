"""Offline replay of the 468 Rust ID acquisition. Uses only Python's standard library."""

import argparse
from base64 import b64encode
from collections import Counter
from copy import deepcopy
import gzip
import lzma
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
ACQUIRE = ROOT / "acquire"
DATA = ROOT / "evidence"
sys.path[:0] = [str(ACQUIRE), str(ROOT)]
import audit
import check_effects
import evidence
import metrics
import pins
import protocol as p
import score
import tables


KIT = "0293aa4aee86941f80bd38db970529e9721510a8ef95a5f73e315a96e0ffeddb"
REGISTRATION = "b411780453769c1d0280f76c0599e7bf853a0bde0f42bd44de1ebe0eae58fef4"
GRAPH = "8fba63461df578e9114ddeaffd86e16c8a613752aa9717c2326b487657b92d6b"
check = p.check


def inventory(folder):
    paths = []
    for path in sorted(folder.rglob("*")):
        check(not path.is_symlink(), "symlink in packet")
        if path.is_file() and path != folder/"SHA256SUMS":
            paths.append(path)
    return "".join(f"{p.file_hash(f)}  {f.relative_to(folder)}\n" for f in paths).encode()


def original(name):
    """Restore the exact retained files used in acquisition, including the stamp equality check."""
    data = (ACQUIRE/name).read_bytes()
    if name in ("run.py", "evidence.py"):
        return data + b"\n"
    if name == "pins.py":
        return data.replace(b'for key in ("queries/feature7.rq"',
                            b'for key in ("base.json", "queries/feature7.rq"')
    return data


def predecessor(folder):
    """Optional cross-check of the 454 sources needed for fresh acquisition."""
    source, old = folder/"source", folder/"acquire"
    check((ACQUIRE/"parent454.sha256").read_bytes() == (source/"registered.sha256").read_bytes()
          and (ACQUIRE/"build454.sha256").read_bytes() == (source/"build.sha256").read_bytes(),
          "different crossover build")
    check((ACQUIRE/"base.json").read_bytes() == (old/"base.json").read_bytes(), "fixture metadata")
    graph = p.decode((source/"graph.json").read_bytes())
    check(p.file_hash(source/"graph.json") == GRAPH and graph["triples"] == p.LIMITS["expected_triples"],
          "fixture reference")
    specs = pins.members(ACQUIRE/"parent454.sha256")
    for name, digest in specs.items():
        if name.startswith(("native/", "driver/", "queries/")) or name in ("build.sh", "pins.py", "source.sha256"):
            check(p.file_hash(old/name) == digest, "454 source "+name)
    check(p.sha(gzip.decompress((old/"native.patch.gz").read_bytes())) == specs["native.patch"],
          "454 frame patch")
    raw = gzip.decompress((source/"engine.json.gz").read_bytes())
    check(p.sha(raw) == pins.members(ACQUIRE/"build454.sha256")["source"], "engine inventory")
    engine = p.decode(raw)
    check(len(engine["source"]) == 539 and engine["tree"] == pins.TREE and engine["kit"] == pins.PARENT
          and engine["prior"] == p.file_hash(source/"engine-build.sha256"), "engine receipt")
    return engine, graph


def registration():
    rec = p.read(DATA/"registration.json", REGISTRATION)
    check(inventory(ACQUIRE) == (ACQUIRE/"SHA256SUMS").read_bytes(), "acquisition inventory")
    pins.seal(rec["public_kit"])
    check(p.file_hash(DATA/"registered.sha256") == KIT, "registered kit")
    private = pins.members(DATA/"registered.sha256")
    public = pins.members(ACQUIRE/"SHA256SUMS")
    check(set(private) == set(public) | {"README.md"}, "source roster")
    for name in set(public)-{"base.json"}:
        check(p.sha(original(name)) == private[name], "source mismatch "+name)
    check(private["base.json"] == pins.members(ACQUIRE/"parent454.sha256")["base.json"]
          and public["base.json"] == rec["graph"], "historical and public store identities")
    hashes = pins.members(ACQUIRE/"build454.sha256")
    check(set(hashes) == pins.FILES and rec["build"] == pins.BUILD
          and hashes[pins.BINARY] == rec["worker"] == pins.BINARY_SHA
          and hashes["kit"] == p.sha((pins.PARENT+"\n").encode())
          and hashes["tree"] == p.sha((pins.TREE+"\n").encode())
          and hashes["source"] == hashes["source.after"]
          and hashes["test.rc"] == hashes["build.rc"] == p.sha(b"0\n"), "binary commitments")
    settings = pins.settings(KIT, [])
    jobs = settings.pop("jobs")
    check(p.wire(settings) == p.wire(rec["common"]) and p.sha(p.wire(jobs)) == rec["launch_digest"],
          "registered controls, answers or schedule")
    reg = dict(**settings, jobs=p.decode(p.wire(jobs)), root="trial", base="graph/base",
               build=dict(program=dict(path="build/"+pins.BINARY)))
    return rec, reg


def sessions():
    data = lzma.decompress((DATA/"sessions.jsonl.xz").read_bytes())
    for line in data.splitlines(keepends=True):
        item = p.decode(line)
        check(p.wire(item) == line, "noncanonical receipt")
        yield item


def responses():
    replies = {}
    check({f.name for f in (DATA/"answers").iterdir()} == {c+".json" for c in p.CASES}, "answer roster")
    for name in p.CASES:
        body = (DATA/"answers"/(name+".json")).read_bytes()
        verdict = p.grade(name, body)
        replies[verdict["body"]] = body
    check(len(replies) == 4, "expected four distinct answer bodies")
    return replies


def inspect(reg, job, item, bodies):
    r = deepcopy(item["receipt"])
    log = item["stderr"].encode("ascii")
    check(p.sha(log) == r["log_sha"], "diagnostic commitment")
    for call in r["calls"]:
        check(call["body"] in bodies, "absent answer")
        call["body"] = b64encode(bodies[call["body"]]).decode("ascii")
    grade = evidence.inspect(reg, job, r, log)
    check(not grade["errors"], f"rejected worker {job['slot']}: {grade['errors']}")
    return grade


def equivalent(actual, reference):
    if type(actual) is not type(reference):
        return False
    if isinstance(actual, dict):
        return actual.keys() == reference.keys() and all(equivalent(actual[k], reference[k]) for k in actual)
    if isinstance(actual, list):
        return len(actual) == len(reference) and all(equivalent(a, b) for a, b in zip(actual, reference))
    if isinstance(actual, float):
        return math.isclose(actual, reference, rel_tol=2e-14, abs_tol=0)
    return actual == reference


def replay(meta, reg, items, bodies):
    first = 0
    stop = meta["elapsed_ns"]
    check(0 < stop and 0 < meta["utc_elapsed_ns"] and pins.in_session(stop, meta["utc_elapsed_ns"]),
          "session cutoff")
    ledger = b"".join(p.wire(item["index"]) for item in items)
    check(p.sha(ledger) == meta["index"], "original index")
    roster, workers, signals, calls = [], [], [], []
    size = 0
    previous = first
    for job, item in zip(reg["jobs"], items, strict=True):
        r, entry = item["receipt"], item["index"]
        check(entry["slot"] == r["slot"] == job["slot"] and entry["errors"] == [], "assignment")
        check(previous <= r["start"] < r["end"] <= stop and
              r["start"] <= (pins.BUDGET-pins.RESERVE)*10**9, "wrong launch order or cutoff")
        previous = r["end"]
        check(type(item["original_bytes"]) is int and item["original_bytes"] > 0, "receipt size")
        size += item["original_bytes"] + len(item["stderr"].encode("ascii"))
        grade = inspect(reg, job, item, bodies)
        roster.append((job, grade))
        audit.append_slots(calls, job, "verified", grade)
        workers.append(dict(**entry, rss=r["rss"], phase=job["phase"], panel=job["panel"],
                            cache_mb=job["cache_mb"], arm=job["arm"], block=job["block"],
                            user_us=r["user_us"], kernel_us=r["kernel_us"], exit=r["exit"],
                            load_before=r["load_before"], load_after=r["load_after"],
                            open_ns=r["ready_ns"]-r["start"], elapsed_ns=r["end"]-r["start"]))
        if job["trace"]:
            signals.append(dict(slot=job["slot"], phase=job["phase"], cache_mb=job["cache_mb"],
                                panel=job["panel"], arm=job["arm"],
                                calls=[detail["route"] for detail in grade["details"]]))
    check(size <= pins.RAW_LIMIT and not evidence.coherence(roster) and len(workers) == 324
          and len(calls) == 972 and len(signals) == 36, "coverage or coherence")
    check({c["body"] for c in calls} == bodies.keys(), "answer use")
    for call in calls:
        if call["phase"] == "timed":
            check(not call["route"], "trace on timed call")
            call["credit_ns"] = call["ns"]
    pairs = metrics.paired_rows(calls)
    contrasts, profiles, controls, crossings = metrics.compare(pairs)
    report = dict(plan=meta["plan"], close=meta["close"], valid=True, workers=workers,
                  drift=[], routes=signals, capacities=reg["capacities"], predictions=reg["predictions"],
                  forecasts=reg["forecasts"], forecast_table=reg["forecast_table"], raw_bytes=size,
                  heldout_drift=evidence.coherence(roster, heldout=True), utc_elapsed_ns=meta["utc_elapsed_ns"],
                  recheck_failure=None, stopped="", elapsed_ns=stop,
                  worker_slots=dict(Counter(c["worker"] for c in calls)),
                  responses=dict(Counter(c["response"] for c in calls)),
                  diagnostics=metrics.diagnostic_pairs(calls), contrasts=contrasts, profiles=profiles,
                  controls=controls, crossings=crossings, processes=metrics.processes(workers),
                  timing_hypotheses=metrics.hypotheses(contrasts, crossings))
    raw = lzma.decompress((DATA/"report.json.xz").read_bytes())
    saved = p.decode(raw)
    encoded = p.wire(report)
    check(p.sha(raw) == meta["report"] and p.wire(saved) == raw and
          p.wire(saved["workers"]) == p.wire(workers) and equivalent(p.decode(encoded), saved),
          "audit drift")
    for label, group in (("calls", calls), ("pairs", pairs), ("diagnostics", report["diagnostics"])):
        check(p.sha(tables.tsv(group)) == meta["ledgers"][label], "original ledger "+label)
    return saved, calls, pairs, raw == encoded


def forecast_commitment(meta, report):
    """Reconstruct the historical score receipt. Unexpected counts are a result, never an exclusion."""
    expected = list(score.predictions())
    rows = score.compare(report["diagnostics"], expected)
    stats = score.totals(rows)
    files = {"predictions.tsv": p.sha(tables.tsv(expected)),
             "scores.tsv": p.sha(tables.tsv(rows)), "totals.tsv": p.sha(tables.tsv(stats))}
    rec = dict(plan=meta["plan"], close=meta["close"], predictions=report["predictions"], files=files)
    check(files["predictions.tsv"] == report["forecast_table"] and
          p.sha(p.wire(rec)) == meta["score"], "historical scoring commitment")
    return sum(r["individual_exact"] for r in stats), sum(r["individual_counts"] for r in stats)


def challenges(reg, items, bodies):
    """Tamper below the outer seals. Rejection must come from regrading the changed receipt."""
    def reject(slot, change):
        item = deepcopy(items[slot])
        change(item["receipt"])
        try:
            inspect(reg, reg["jobs"][slot], item, bodies)
        except ValueError:
            return
        raise ValueError("accepted malformed session")

    reject(0, lambda r: r.update(ready=""))
    reject(0, lambda r: r.update(exit=1))
    reject(0, lambda r: r.update(rss=0))
    reject(0, lambda r: r.update(kernel_us=-1))
    reject(0, lambda r: r["launch"]["argv"].__setitem__(2, "256"))
    reject(0, lambda r: r["calls"][1].update(body=r["calls"][0]["body"]))
    reject(0, lambda r: r["calls"][0].update(choice="O"))
    reject(0, lambda r: r["calls"][2].update(stderr_end=1))
    reject(18, lambda r: r["launch"]["env"].update(TL_MERGE_SIP="fence"))
    reject(18, lambda r: r["launch"]["env"].update(TRIPLELIGHT_TRACE_BLOCK_CACHE="1"))
    reject(18, lambda r: r["calls"][0]["result"].update(start=2))
    reject(18, lambda r: r["calls"][1]["result"].update(ids_ns=0))
    reject(18, lambda r: r["calls"][2]["result"].update(status="timeout"))
    reject(18, lambda r: r["calls"][2].update(sent="0"*64))
    reject(18, lambda r: r["calls"][2].update(begin=r["calls"][0]["begin"]))
    reject(323, lambda r: r["calls"].pop())


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--tests", action="store_true", help="challenge grading on sixteen damaged receipts")
    parser.add_argument("--render", type=Path, help="regenerate views in a new external directory")
    parser.add_argument("--crossover", type=Path, help="also verify the separate 454 worker source inventory")
    args = parser.parse_args()
    check(inventory(ROOT) == (ROOT/"SHA256SUMS").read_bytes(), "packet inventory")
    meta, reg = registration()
    if args.crossover:
        predecessor(args.crossover)
    items, bodies = list(sessions()), responses()
    if args.tests:
        challenges(reg, items, bodies)
    report, calls, pairs, exact = replay(meta, reg, items, bodies)
    check_effects.verify(calls, pairs, report)
    hits, total = forecast_commitment(meta, report)
    views = tables.outputs(report, items, calls, pairs, bodies)
    for name, data in views.items():
        check(data == (ROOT/name).read_bytes(), "view drift "+name)
    if args.render:
        dest = args.render.resolve()
        check(not dest.is_relative_to(ROOT), "choose a separate destination")
        dest.mkdir(mode=0o700)
        for name, data in views.items():
            (dest/name).write_bytes(data)
    print("Verified 324 workers, 972 typed answers, 864 timed and 108 diagnostic calls.")
    print("Verified 720 pairs, 45 effects, 12 controls, 15 crossings and 450 PSO diagnostics.")
    print(f"Prediction matches on individual counts: {hits}/{total}.")
    print("Original audit reproduced " + ("byte for byte." if exact else "within floating-point tolerance."))


if __name__ == "__main__":
    main()
