"""Re-grade the BI11 crossover, reconstruct three reports and verify the published tables."""
import argparse
from base64 import b64encode
from collections import Counter
from copy import deepcopy
import gzip
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
ACQUIRE = ROOT / "acquire"
EVIDENCE = ROOT / "evidence"
SOURCE = ROOT / "source"
sys.path[:0] = [str(ACQUIRE), str(ROOT)]
import audit
import capacity
import evidence
import geometry
import pins
import protocol as p
import tables

KIT = "0a5720d8c44753f91b5b6a1c92e095958b735f847ba973d0792000a16a3bdb7f"
BUILD = "508902762bd7f66ff1eedc4787e12391b4fc3e2353a4e353431d0a2b17dbbc4b"
SUMMARY = "8357ff71ac478e26e8ef4dfcf5f22a5db325db614342e6388418f5ecd3fc1300"
REPORTS = {
    256: "c35bf7edfeffc455abe069285f7830abe15ec3aec8fb4499551e796b5206da5e",
    128: "644bfe61fc31a53730b45dd16b3e95e5898e6d52bed7ef1574a52b69b4c5d015",
    384: "ee09cf06009d967cb9b51c65720a9ec87bb7ceac29f104e3f6934571366c08d9",
}
check = p.check


def inventory(folder):
    entries = []
    for f in folder.rglob("*"):
        check(not f.is_symlink(), "symlink in packet")
        if f.is_file() and f != folder/"SHA256SUMS":
            entries.append(str(f.relative_to(folder)))
    return "".join(p.file_hash(folder/k)+"  "+k+"\n" for k in sorted(entries)).encode()


def original_bytes(name):
    """Undo only publication formatting. The archived README and local file stamps are excluded."""
    if name == "native.patch":
        return gzip.decompress((ACQUIRE/"native.patch.gz").read_bytes())
    data = (ACQUIRE/name).read_bytes()
    if name == "tests.py":
        data = data.replace(b"import copy\nimport gzip\n", b"import copy\n")
        data = data.replace(b'gzip.decompress((p.HERE/"native.patch.gz").read_bytes()).decode("utf-8")',
                            b'(p.HERE/"native.patch").read_text()')
    if name in {"run.py", "capacity.py", "audit.py", "protocol.py", "geometry.py",
                "tests.py", "evidence.py"}:
        data += b"\n"
    return data


def engine():
    raw = gzip.decompress((SOURCE/"engine.json.gz").read_bytes())
    prior = SOURCE/"engine-build.sha256"
    check(p.file_hash(prior) == pins.ORIGINAL and
          pins.members(prior)["tree"] == p.sha((pins.TREE+"\n").encode()), "earlier build identity")
    hashes = pins.members(SOURCE/"build.sha256")
    check(p.file_hash(SOURCE/"build.sha256") == BUILD and set(hashes) == pins.FILES, "build identity")
    check(hashes["source"] == hashes["source.after"] == p.sha(raw), "source before and after")
    check(hashes["kit"] == p.sha((KIT+"\n").encode())
          and hashes["tree"] == p.sha((pins.TREE+"\n").encode())
          and hashes["test.rc"] == hashes["build.rc"] == p.sha(b"0\n"), "build provenance")
    info = p.decode(raw)
    check(info["kit"] == KIT and info["prior"] == pins.ORIGINAL and info["tree"] == pins.TREE,
          "candidate identity")
    files = info["source"]
    check(len(files) == 539 and all(not Path(k).is_absolute() and ".." not in Path(k).parts
                                    for k in files), "engine inventory")
    for rel, digest in pins.members(ACQUIRE/"source.sha256").items():
        if rel.startswith("crates/") or rel in {"Cargo.toml", "Cargo.lock"}:
            check(files[rel] == digest, "engine source "+rel)
        if rel.endswith(("/worker.py", "/framed.py")):
            check(p.file_hash(ACQUIRE/"driver"/Path(rel).name) == digest, "transport source")
    return files


def registration():
    record = p.decode((EVIDENCE/"registration.json").read_bytes())
    common = record["common"]
    check(record["registered_kit"] == common["kit"] == p.file_hash(SOURCE/"registered.sha256")
          == KIT, "historical commitment")
    check(inventory(ACQUIRE) == (ACQUIRE/"SHA256SUMS").read_bytes(), "public acquisition inventory")
    pins.seal(record["public_kit"])
    private = pins.members(SOURCE/"registered.sha256")
    public = pins.members(ACQUIRE/"SHA256SUMS")
    check(set(public) == (set(private) - {"native.patch", "README.md"}) | {"native.patch.gz"},
          "public source roster")
    for name in private.keys()-{"README.md", "base.json"}:
        check(p.sha(original_bytes(name)) == private[name], "driver source "+name)
    engine()
    build = common["build"]
    check(build["pin"] == BUILD and build["program"]["path"] == "build/"+pins.BINARY and
          build["program"]["sha"] == pins.members(SOURCE/"build.sha256")[pins.BINARY], "binary")
    check(common["version"] == pins.VERSION and common["session_s"] == pins.BUDGET
          and common["prior_report"] == pins.REPORT and common["tree"] == pins.TREE
          and common["env"] == p.BASE_ENV and common["base"] == "graph/base"
          and common["queries"] == p.references() and common["predicted"] == geometry.verify(),
          "registered inputs")
    graph = p.decode((SOURCE/"graph.json").read_bytes())
    snap = common["snapshot"]
    check(snap == p.decode((ACQUIRE/"base.json").read_bytes()) and
          graph["generator"] == pins.members(ACQUIRE/"source.sha256")["bench/vldb/workload.py"]
          and graph["triples"] == p.LIMITS["expected_triples"]
          and graph["files"]["MANIFEST"]["sha"] == snap["manifest"]
          and {k: [0, 0, x["bytes"], 0, 0] for k, x in graph["files"].items()} == snap["stamps"],
          "graph reference")
    summary = p.read(EVIDENCE/"summary.json", SUMMARY)
    check([r["cache_mb"] for r in record["runs"]] == list(REPORTS), "study order")
    for run, seals in zip(record["runs"], summary["inputs"], strict=True):
        cap = run["cache_mb"]
        check({k: run[k] for k in ("cache_mb", "pin", "close")} == seals
              and run["report"] == REPORTS[cap] and p.sha(p.wire(p.schedule(cap))) == run["schedule"],
              "study registration")
    return record, summary


def sessions(cache):
    raw = gzip.decompress((EVIDENCE/f"sessions{cache}.jsonl.gz").read_bytes())
    for line in raw.splitlines(keepends=True):
        data = p.decode(line)
        check(p.wire(data) == line, "noncanonical session")
        yield data


def responses():
    replies = {}
    for path in (EVIDENCE/"bodies").glob("*.json"):
        body = path.read_bytes()
        check(p.sha(body) == path.stem, "response identity")
        replies[path.stem] = body
    check(len(replies) == 3, "response count")
    return replies


def inspect(reg, job, item, bodies):
    receipt = deepcopy(item["receipt"])
    log = item["stderr"].encode("ascii")
    check(p.sha(log) == receipt["log_sha"], "stderr digest")
    for call in receipt["calls"]:
        check(call["body"] in bodies, "missing response")
        call["body"] = b64encode(bodies[call["body"]]).decode("ascii")
    grade = evidence.inspect(reg, job, receipt, log)
    check(not grade["errors"], f"slot {job['slot']} failed {grade['errors']}")
    for row in grade["details"]:
        trace = row["route"]
        if trace:
            check(trace["merges"] == trace["pso"] == trace["completed"] ==
                  int(row["case"] != "types3"), "merge coverage")
    return grade


def equivalent(a, b):
    """Allow small math-library differences only for recomputed floating summaries."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equivalent(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(equivalent(x, y) for x, y in zip(a, b))
    if isinstance(a, float):
        return math.isclose(a, b, rel_tol=2e-14, abs_tol=0)
    return a == b


def process_summaries(workers):
    groups = []
    for panel in p.PANELS:
        for arm in p.ARMS:
            rows = [w for w in workers if w["phase"] == "timed" and
                    (w["panel"], w["arm"]) == (panel, arm)]
            check(len(rows) == 16, "process coverage")
            groups.append(dict(panel=panel, arm=arm, max_rss=max(w["rss"] for w in rows),
                               open_ns=audit.rank([w["open_ns"] for w in rows]),
                               elapsed_qps=16*len(p.runs(panel, arm))*1e9/sum(w["elapsed_ns"] for w in rows)))
    return groups


def replay(reg, run, rows, bodies):
    cap = run["cache_mb"]
    primary = cap == 256
    first, last = run["start_ns"], run["stop_ns"]
    check(0 <= first < last <= first+pins.BUDGET*10**9, "session limit")
    check(p.sha(b"".join(p.wire(item["index"]) for item in rows)) == run["index"], "original index")
    calls, workers, routes, roster = [], [], [], []
    previous = first
    for job, row in zip(reg["jobs"], rows, strict=True):
        r, entry = row["receipt"], row["index"]
        check(entry["slot"] == r["slot"] == job["slot"] and entry["errors"] == [], "index order")
        check(previous <= r["start"] < r["end"] <= last and
              r["start"]-first <= (pins.BUDGET-120)*10**9, "clock order or launch cutoff")
        previous = r["end"]
        grade = inspect(reg, job, row, bodies)
        roster.append((job, grade))
        audit.append_slots(calls, job, "verified", grade)
        workers.append(dict(**entry, phase=job["phase"], panel=job["panel"], arm=job["arm"],
                            block=job["block"], rss=r["rss"], user_us=r["user_us"], kernel_us=r["kernel_us"],
                            open_ns=r["ready_ns"]-r["start"], elapsed_ns=r["end"]-r["start"]))
        if job["trace"]:
            routes.append(dict(slot=job["slot"], phase=job["phase"], panel=job["panel"],
                               arm=job["arm"], calls=[v["route"] for v in grade["details"]]))
    check(len(calls) == (864 if primary else 96) and len(workers) == (288 if primary else 32)
          and len(routes) == 32 and not evidence.coherence(roster)
          and {r["body"] for r in calls} == bodies.keys(), "coverage")
    for row in calls:
        if row["phase"] == "timed":
            check(primary and not row["route"], "trace on timed call")
            row["credit_ns"] = row["ns"]
    check(sum(bool(c["credit_ns"]) for c in calls) == (768 if primary else 0), "timing credit")
    report = dict(plan=run["pin"], close=run["close"], valid=True, drift=[], recheck_failure=None,
                  workers=workers, routes=routes, study=reg["study"], cache_mb=cap, elapsed_ns=last-first,
                  worker_slots=dict(Counter(c["worker"] for c in calls)),
                  responses=dict(Counter(c["response"] for c in calls)), diagnostics=audit.diagnostic_pairs(calls))
    pairs = []
    if primary:
        report["contrasts"], pairs, report["profiles"], report["controls"] = audit.compare(calls)
        report["processes"] = process_summaries(workers)
        check(len(pairs) == 240 and len(report["contrasts"]) == 120 and len(report["controls"]) == 8,
              "comparison coverage")
    raw = gzip.decompress((EVIDENCE/f"report{cap}.json.gz").read_bytes())
    saved = p.decode(raw)
    check(p.sha(raw) == REPORTS[cap] and p.wire(saved) == raw and equivalent(report, saved), "report drift")
    for label, group in (("calls", calls), ("pairs", pairs), ("diagnostics", report["diagnostics"])):
        check(p.sha(tables.tsv(group)) == run[label], "original ledger "+label)
    return saved, calls, pairs, p.wire(report) == raw


def negative_tests(reg, rows, bodies):
    def reject(slot, mutate):
        test = deepcopy(rows[slot])
        mutate(test["receipt"])
        try:
            inspect(reg, reg["jobs"][slot], test, bodies)
        except ValueError:
            return
        raise ValueError("accepted corrupted session")
    reject(0, lambda r: r["calls"][0].update(choice="F"))
    reject(1, lambda r: r["calls"][1].update(sent=r["calls"][2]["body"]))
    reject(2, lambda r: r["calls"][1].update(body=r["calls"][0]["body"]))
    reject(3, lambda r: r["calls"][1].update(begin=r["calls"][0]["begin"]))
    reject(4, lambda r: r["calls"][0].update(stderr_end=0))
    reject(5, lambda r: r["launch"]["env"].pop(p.CACHE))
    reject(6, lambda r: r.update(rss=-1))
    reject(7, lambda r: r.update(exit=9))
    reject(8, lambda r: r["calls"].pop())
    reject(9, lambda r: r["calls"][0]["result"].update(status="timeout"))
    reject(10, lambda r: r["calls"][0]["result"].update(start=2))
    reject(11, lambda r: r["launch"]["argv"].__setitem__(2, "384"))
    reject(16, lambda r: r["launch"]["env"].update({p.TRACE: "1"}))
    reject(17, lambda r: r.update(ready=""))


def reconstruct(tests):
    registration_data, summary = registration()
    bodies = responses()
    plans, all_rows, all_calls = {}, [], []
    exact, pairs = True, []
    for run in registration_data["runs"]:
        cap = run["cache_mb"]
        reg = dict(registration_data["common"], root=f"session{cap}", study=p.study(cap),
                   limits=dict(p.LIMITS, cache_mb=cap), jobs=p.decode(p.wire(p.schedule(cap))))
        rows = list(sessions(cap))
        saved, calls, paired, match = replay(reg, run, rows, bodies)
        if cap == 256 and tests:
            negative_tests(reg, rows, bodies)
        exact &= match
        plans[cap] = reg, saved, run["start_ns"], run["stop_ns"]
        all_rows.extend(rows)
        all_calls.extend(calls)
        pairs.extend(paired)
    inputs, counters = capacity.compare(plans)
    check(inputs == summary["inputs"] and len(counters) == summary["rows"] == 450 and
          p.sha(tables.tsv(counters)) == summary["counters_sha256"], "capacity ledger")
    derived = tables.outputs(plans, all_rows, all_calls, pairs, counters)
    return derived, exact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tests", action="store_true", help="exercise fourteen damaged receipts")
    parser.add_argument("--render", type=Path, help="write regenerated views into a new directory")
    args = parser.parse_args()
    if not args.render:
        check(inventory(ROOT) == (ROOT/"SHA256SUMS").read_bytes(), "packet inventory")
    outputs, exact = reconstruct(args.tests)
    if args.render:
        args.render.mkdir(mode=0o700)
        for name, data in outputs.items():
            (args.render/name).write_bytes(data)
    else:
        for name, data in outputs.items():
            check(data == (ROOT/name).read_bytes(), "derived output "+name)
    print("Verified 352 workers, 1,056 exact answers, 768 timed calls, 288 diagnostic calls and 450 counter rows.")
    print("Original reports reconstructed " + ("byte for byte." if exact else "within floating-point tolerance."))


if __name__ == "__main__":
    main()
