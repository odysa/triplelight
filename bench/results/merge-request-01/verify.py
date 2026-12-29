"""Verify the released BI merge trial without binaries, a store or network access."""
import argparse
from base64 import b64encode
from copy import deepcopy
from collections import Counter
import gzip
import math
from pathlib import Path
import re
import sys

BASE = Path(__file__).resolve().parent
ACQUIRE = BASE / "acquire"
SOURCE = BASE / "source"
EVIDENCE = BASE / "evidence"
sys.path.insert(0, str(ACQUIRE))
import audit
import evidence
import pins
import protocol as p

sys.path.insert(0, str(BASE))
import tables

PLAN = "517ce2d2c4c1069c531d275c93fc23c2f21fe4d01cda3f9d3f0234fd27063a89"
CLOSE = "fee068055c09e3d62875a4455d4b4e54ae1b314ec7d10abc8b0fb39f673f8366"
REPORT = "5a3c3e2317ba5a4b929a8726dbf881aa870090b2e1ac47da5bf40cde6af7c7f3"
DRIVER = "90cc57d0692d0c8e0e52656c99da7a0cd9189d382173e4cdce13876c686721cf"
CANDIDATE = "8f9496f726636ec5cb0f65f6fa16eb39e69068c1b7000c51c66a3df67191d901"
TREE = "c18545bd32a30713290de4ab548d7df7ead49fb6"
# The repository copy has one final LF on each of these source files.
# The first sanitized inventory and the registered programs both used two.
CHECKOUT = "031ebc9f8f45da0da4047de23fa09b2a66c448b76d9e1f7b3add2181d0a45198"
RESTORED = "2e758b8d30d5a4594bfc1f77ae7a1fc13e547a6abae73166d4416ddccd29b20d"
TERMINAL_BLANK = frozenset({
    "audit.py", "evidence.py", "geometry.py", "pins.py",
    "protocol.py", "run.py", "test_session.py", "tests.py",
})
check = p.check


def inventory(folder):
    files = []
    for f in folder.rglob("*"):
        check(not f.is_symlink(), "symbolic link in packet")
        if f.is_file() and f != folder / "SHA256SUMS":
            files.append(str(f.relative_to(folder)))
    return "".join(p.file_hash(folder / name) + "  " + name + "\n" for name in sorted(files)).encode()


def restore_driver(files):
    """Recover the original sanitized source bytes without normalizing anything else."""
    check(TERMINAL_BLANK <= files.keys(), "missing archived script")
    restored = files.copy()
    for name in TERMINAL_BLANK:
        data = files[name]
        check(data.endswith(b"\n") and not data.endswith(b"\n\n"), "unexpected line ending " + name)
        restored[name] = data + b"\n"
    manifest = "".join(p.sha(restored[k]) + "  " + k + "\n" for k in sorted(restored)).encode()
    check(p.sha(manifest) == RESTORED, "recovered driver differs")
    restored["SHA256SUMS"] = manifest
    return restored


def driver_files():
    """Check checkout bytes before using the explicitly named recovery rule."""
    manifest = ACQUIRE / "SHA256SUMS"
    check(p.file_hash(manifest) == CHECKOUT and inventory(ACQUIRE) == manifest.read_bytes(),
          "checkout driver inventory")
    return {name: (ACQUIRE / name).read_bytes() for name in pins.members(manifest)}


def read_lines(path):
    for line in path.read_bytes().splitlines(keepends=True):
        row = p.decode(line)
        check(p.wire(row) == line, "noncanonical line")
        yield row


def registration():
    restored = restore_driver(driver_files())
    meta = p.decode((EVIDENCE / "commitments.json").read_bytes())
    check((meta["original_plan"], meta["original_close"], meta["original_report"],
           meta["original_kit"], meta["candidate_patch"]) == (PLAN, CLOSE, REPORT, DRIVER, CANDIDATE),
          "wrong study")
    check(p.file_hash(SOURCE / "registered.sha256") == DRIVER, "registered driver manifest")
    check(p.file_hash(SOURCE / "early.sha256") == meta["early_kit"], "early manifest")
    previous = pins.members(SOURCE / "early.sha256")
    original = pins.members(SOURCE / "registered.sha256")
    public = {name: p.sha(data) for name, data in restored.items() if name != "SHA256SUMS"}
    check(previous.keys() == original.keys() and
          {k for k in previous if previous[k] != original[k]} == {"README.md", "pins.py"},
          "registration change")
    check(p.sha(gzip.decompress((SOURCE / "early-pins.py.gz").read_bytes())) == previous["pins.py"],
          "early enrollment code")
    check(public.keys() == original.keys() - {"README.md"} and
          {k for k in public if public[k] != original[k]} == {"base.json"}, "driver source changed")
    patch = gzip.decompress((SOURCE / "candidate.patch.gz").read_bytes())
    check(p.sha(patch) == CANDIDATE, "candidate bytes")
    before = pins.members(SOURCE / "before.sha256")
    after = pins.members(SOURCE / "after.sha256")
    paths = re.findall(r"^diff --git a/(\S+) b/(\S+)$", patch.decode(), re.M)
    check(len(paths) == len(after) == 47 and set(after) == {y for x, y in paths}
          and len(before) == 45 and set(before) <= {x for x, y in paths}, "changed file coverage")
    check(public["driver/worker.py"] == after["bench/vldb/wdbench/worker.py"], "candidate launcher")
    reg = p.read(EVIDENCE / "design.json")
    check(reg["kit"] == meta["public_kit"] == p.sha(restored["SHA256SUMS"])
          and p.sha(p.wire(reg["jobs"])) == meta["schedule"], "schedule or public kit")
    # The on-disk verifier reads the local manifest. Use its separate pinned
    # digest only after the restored bytes have passed both historical checks.
    pins.verify(dict(reg, kit=CHECKOUT))
    for role, build in reg["builds"].items():
        check(build["pin"] == meta["original_builds"][role], "build manifest")
        entries = {path: h for h, path in (line.split("  ", 1) for line in build["entries"].splitlines())}
        tree = TREE if role == "candidate" else pins.BASE_TREE
        check(entries["tree"] == p.sha((tree+"\n").encode()), "source tree")
        check(entries["server.rc"] == entries["workers.rc"] == p.sha(b"0\n"), "build status")
        if role == "candidate":
            check(entries["intake08.diff"] == CANDIDATE, "candidate registration")
        sources = after if role == "candidate" else before
        check(all(build["sources"][name] == sources[name] for name in build["sources"].keys() & sources.keys()),
              "enrolled source mismatch")
    graph = p.decode((SOURCE / "graph.json").read_bytes())
    snap = reg["snapshot"]
    check(graph["files"]["MANIFEST"]["sha"] == snap["manifest"] and
          graph["triples"] == p.LIMITS["expected_triples"] and
          graph["generator"] == pins.members(ACQUIRE / "source.sha256")["bench/vldb/workload.py"] and
          {k: v["bytes"] for k, v in graph["files"].items()} == {k: v[2] for k, v in snap["stamps"].items()},
          "graph reference mismatch")
    index = EVIDENCE / "index.jsonl"
    check(p.file_hash(index) == meta["index"], "original index")
    report = p.read(EVIDENCE / "report.json", REPORT)
    check(report["valid"] is True and report["plan"] == PLAN and report["close"] == CLOSE and
          not report["drift"] and report["recheck_failure"] is None and
          0 < report["elapsed_ns"] == meta["elapsed_ns"] <= pins.BUDGET * 10**9, "study disqualified")
    previous = p.decode((EVIDENCE / "prior.json").read_bytes())
    prior = [c for study in previous for c in study["calls"]]
    check([len(study["calls"]) for study in previous] == [4, 30] and
          [study["valid"] for study in previous] == [True, False] and
          all(c["verdict"] == "no_pso_merge" for c in prior) and
          Counter(c["reference"] for c in prior) == {"exact":28, "terms_or_multiplicity":6} and
          all((c["case"] == "q4") == (c["reference"] != "exact") for c in prior), "prior scope")
    return reg, meta, list(read_lines(index)), report


def answers():
    bodies = {}
    for f in (EVIDENCE / "bodies").glob("*.json"):
        data = f.read_bytes()
        check(p.sha(data) == f.stem, "response body digest")
        bodies[f.stem] = data
    check(len(bodies) == 3, "unexpected body count")
    return bodies


def inspect(reg, job, row, bodies):
    receipt = deepcopy(row["receipt"])
    log = row["stderr"].encode()
    check(p.sha(log) == receipt["log_sha"], "stderr digest")
    if job["mode"] == "http":
        check(receipt["launch"]["port"] == 49152+job["slot"], "port label")
    else:
        check(receipt["log_sha"] == row["original_stderr_sha256"], "embedded log changed")
    check(all(type(receipt[k]) is int and receipt[k] >= 0 for k in ("kernel_us", "user_us", "rss")),
          "resource counters")
    for call in receipt["calls"]:
        check(call["body"] in bodies, "missing response")
        call["body"] = b64encode(bodies[call["body"]]).decode()
    grade = evidence.inspect(reg, job, receipt, log)
    check(not grade["errors"], f"slot {job['slot']} failed {grade['errors']}")
    for detail in grade["details"]:
        tr = detail["route"]
        if tr:
            n = int(detail["case"] != "types3")
            check(tr["merges"] == tr["pso"] == tr["completed"] == n, "merge count")
    return grade


def same(left, right):
    """Geometric means can differ by the final bit across math library implementations."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    if isinstance(left, float):
        return math.isclose(left, right, rel_tol=2e-14, abs_tol=0)
    return left == right


def replay(reg, meta, entries, report, records):
    last = 0
    roster, workers, routes, calls = [], [], [], []
    bodies = answers()
    for job, entry, row in zip(reg["jobs"], entries, records, strict=True):
        r = row["receipt"]
        check(entry["slot"] == r["slot"] == job["slot"] and not entry["errors"], "assignment drift")
        check(last <= r["start"] < r["end"] <= report["elapsed_ns"], "worker overlap")
        check(r["start"] <= (pins.BUDGET-120)*10**9, "worker starts outside admission")
        last = r["end"]
        grade = inspect(reg, job, row, bodies)
        roster.append((job, grade))
        audit.append_slots(calls, job, "verified", grade)
        workers.append(dict(**entry, phase=job["phase"], mode=job["mode"], arm=job["arm"], block=job["block"],
                            rss=r["rss"], user_us=r["user_us"], kernel_us=r["kernel_us"],
                            open_ns=r["ready_ns"]-r["start"], elapsed_ns=r["end"]-r["start"]))
        if job["trace"]:
            routes.append(dict(slot=job["slot"], startup=grade["startup"],
                               calls=[item["route"] for item in grade["details"]]))
    check(not evidence.coherence(roster), "inconsistent diagnostics")
    check(len(workers) == 168 and len(calls) == 1008 and {r["body"] for r in calls} == bodies.keys(),
          "coverage")
    check(Counter(c["phase"] for c in calls) == {"before":72, "timed":864, "after":72}, "phase count")
    check(Counter(c["route"] for c in calls) == {
        "":936, "off":24, "accepted":12, "declined":12, "absent":24}, "diagnostic coverage")
    check(sum(w["mode"] == "http" for w in workers) == 56 and
          sum(r["startup"] is not None for r in routes) == 4, "startup coverage")
    for r in calls:
        if r["phase"] == "timed":
            r["credit_ns"] = r["ns"]
    contrasts, pairs, profiles = audit.compare(calls)
    check(len(pairs) == 1296 and len(contrasts) == 108 and len(profiles) == 24, "contrast coverage")
    processes = []
    for mode in p.MODES:
        for arm in p.ARMS:
            group = [w for w in workers if w["phase"] == "timed" and w["mode"] == mode and w["arm"] == arm]
            check(len(group) == 12, "process coverage")
            processes.append(dict(mode=mode, arm=arm, elapsed_qps=72*1e9/sum(w["elapsed_ns"] for w in group),
                                  open_ns=audit.rank([w["open_ns"] for w in group]),
                                  max_rss=max(w["rss"] for w in group)))
    regenerated = dict(plan=PLAN, close=CLOSE, elapsed_ns=meta["elapsed_ns"], valid=True, drift=[],
                       responses=dict(Counter(r["response"] for r in calls)),
                       worker_slots=dict(Counter(r["worker"] for r in calls)), recheck_failure=None,
                       contrasts=contrasts, profiles=profiles, processes=processes, routes=routes, workers=workers)
    check(same(regenerated, report), "report difference")
    check(p.sha(tables.tsv(calls, fill=False)) == meta["original_calls"], "original call ledger")
    check(p.sha(tables.tsv(pairs, fill=False)) == meta["original_pairs"], "original pair ledger")
    return calls, pairs, p.sha(p.wire(regenerated)) == REPORT


def negative_tests(reg, records):
    files = driver_files()

    def reject_driver(changed):
        try:
            restore_driver(changed)
        except ValueError:
            return
        raise ValueError("accepted corrupted driver")

    for name in TERMINAL_BLANK:
        reject_driver({k: v for k, v in files.items() if k != name})
        reject_driver({**files, name: files[name] + b"\n"})
        reject_driver({**files, name: b"# modified\n" + files[name]})
    reject_driver({**files, "driver/worker.py": files["driver/worker.py"] + b"\n"})

    bodies = answers()
    def reject(slot, change):
        packet = deepcopy(records[slot])
        change(packet["receipt"])
        try:
            inspect(reg, reg["jobs"][slot], packet, bodies)
        except ValueError:
            return
        raise ValueError("accepted corrupted session")
    reject(1, lambda r: r["launch"]["argv"].append("--merge-sip=off"))
    reject(2, lambda r: r["launch"]["env"].clear())
    reject(3, lambda r: r["calls"][0].update(stderr_end=0))
    reject(4, lambda r: r["calls"].pop())
    reject(7, lambda r: r["calls"][1].update(body=r["calls"][0]["body"]))
    reject(10, lambda r: r.update(ready=""))
    reject(11, lambda r: r.update(kernel_us=-1))
    reject(12, lambda r: r["calls"][0]["result"].update(wall_ns=0))
    reject(20, lambda r: r["launch"]["env"].update(TRIPLELIGHT_TRACE_MERGE_SIP="1"))
    reject(167, lambda r: r.update(exit=127))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--tests", action="store_true", help="also exercise driver and session rejection checks")
    cli.add_argument("--render", type=Path, help="write derived tables and chart in a new directory")
    options = cli.parse_args()
    if options.render is None:
        check(inventory(BASE) == (BASE/"SHA256SUMS").read_bytes(), "packet inventory")
    reg, meta, index, report = registration()
    records = list(read_lines(EVIDENCE / "sessions.jsonl"))
    calls, pairs, exact = replay(reg, meta, index, report, records)
    if options.tests:
        negative_tests(reg, records)
    derived = tables.outputs(report, calls, pairs, records)
    if options.render is not None:
        options.render.mkdir()
        for name, payload in derived.items():
            (options.render / name).write_bytes(payload)
    else:
        for name, payload in derived.items():
            check(payload == (BASE/name).read_bytes(), "derived file differs " + name)
    print("Verified 168 workers, 1,008 exact answers, 56 HTTP startup counts and 1,296 paired observations.")
    print("Reconstructed original report:", "byte match" if exact else "numerical match (math library differences)")


if __name__ == "__main__":
    main()
