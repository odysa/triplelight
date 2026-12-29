"""Read the closed local archive once. No paths or exception strings cross this boundary."""

from pathlib import Path

import contract as c
import evidence
import protocol as p

EXEC = dict(ids="wdbench-ids", owned="wdbench-owned", http="triplelight")


def member(path, cap):
    p.check(path.is_file() and path.resolve() == path and path.stat().st_size <= cap, "archive member")
    return path


def plan(reg, pin):
    """Return only portable commitments. Validate each private absolute path in memory."""
    p.check((reg["version"], reg["kit"]) == p.kit(reg["panel"]) and reg["env"] == p.BASE_ENV
            and reg["disk"] == p.DISK and reg["session_s"] == p.TIME
            and p.wire(reg["queries"]) == p.wire(p.references()), "wrong private kit")
    p.check(reg["snapshot"]["manifest"] == p.MANIFEST and
            reg["snapshot"]["sample_sha256"] == "c867dd817ecbbf89ffd035e36c6cd2477b2daf45add20112560048e85730cc98"
            and reg["snapshot"]["pinned203"] == "7bc6f1896f04d2d980551ec427b5b969452e065c5dad9e9ceaabd4a94005aa0d",
            "wrong snapshot commitments")
    p.check(Path(reg["root"]).is_absolute() and Path(reg["base"]).is_absolute(), "nonabsolute inputs")
    builds = {}
    for role, item in reg["builds"].items():
        root, release = Path(item["manifest"]).parent, Path(item["release"])
        p.check(root.is_absolute() and release.is_absolute()
                and p.sha(item["entries"].encode()) == item["pin"], "build manifest")
        entries = p.unique([(name, c.digest(h)) for h, name in
                            (line.split("  ", 1) for line in item["entries"].splitlines())])
        if pin in p.ORIGINAL.values():
            tree = ("c29b375ef80691f4dc96575d49edddee740dfe7e" if role=="candidate"
                    else "6ba4520e290aed681c2b696625ed3139e69e8577")
            p.check(entries["tree"] == p.sha((tree+"\n").encode()), "tree digest")
            if role=="candidate":
                p.check(entries["intake07.diff"] ==
                        "ad0d7ae7151994e23e642ab4003bd3469a60d6803e92a757c55274fe059f07fc",
                        "candidate intake")
        group = dict(manifest=item["pin"])
        for mode, name in EXEC.items():
            exe = item["executables"][mode]
            hits = [h for key,h in entries.items() if root/key == release/name]
            p.check(hits == [exe["sha"]] and str(release/name) == exe["path"], "exe commitment")
            group[mode] = hits[0]
        builds[role] = group
    out = dict(plan=pin, blocks=reg["blocks"], panel=reg["panel"], kit=reg["kit"], version=reg["version"],
               controls=reg["policies"], schedule=p.sha(p.wire(reg["jobs"])), builds=builds,
               source_graph=p.GRAPH, snapshot_manifest=reg["snapshot"]["manifest"],
               queries=p.sha(p.wire(reg["queries"])), capture=reg["jena_capture"], limits=reg["limits"])
    dummy = dict.fromkeys(("report", "close", "begin", "ledger"), "0"*64)
    portable = c.registration(dict(out, **dummy))
    p.check(p.wire(portable["jobs"]) == p.wire(reg["jobs"]), "private assignment")
    return out


def extract(root, reg, job, entry, tick):
    calls = []
    dest = evidence.folder(root, job)
    if "blocked" in entry:
        p.check(not dest.exists() and not dest.is_symlink(), "blocked worker present")
        w = dict(**job, state="blocked", stop=entry["blocked"])
        rec, details = None, [dict(status="unissued")]*2
    else:
        receipt = member(dest/"worker.json", 1 << 20)
        rec = p.read(receipt, c.digest(entry["receipt"]))
        log = member(dest/"stderr", 4 << 20).read_bytes()
        p.check(rec["log_sha"] == p.sha(log) and entry["bytes"] == receipt.stat().st_size+len(log),
                "stderr or size")
        p.check({f.name for f in dest.iterdir()} == {"worker.json", "stderr", "scratch"}
                and not (dest/"scratch").is_symlink()
                and rec["scratch_empty"] == (not any((dest/"scratch").iterdir())), "scratch state")
        grade = evidence.inspect(reg, job, rec, log)
        errors, details = grade["errors"], grade["details"]
        p.check(errors == entry["errors"], "read-back changed verdict")
        w = dict(**job, state="invalid" if errors else "verified", errors=errors,
                 receipt=entry["receipt"], bytes=entry["bytes"], start_ns=rec["start"]-tick,
                 open_ns=rec["ready_ns"]-rec["start"], elapsed_ns=rec["end"]-rec["start"],
                 launch_sha=p.sha(p.wire(rec["launch"])) if "launch" in rec else None,
                 ready_sha=p.sha(evidence.unpack(rec.get("ready", ""),4096)), stderr_sha=rec["log_sha"])
        for k in ("rss", "exit", "user_us", "kernel_us", "load_before", "load_after"):
            w[k] = rec.get(k)
    for i, detail in enumerate(details):
        status = detail["status"]
        state = "invalid" if status == "ok" and "error" in detail else status
        call = dict(**job, turn=("first", "repeat")[i], driver=status, response=state)
        if status != "unissued":
            turn = rec["calls"][i]
            result = turn["result"]
            call.update(begin_ns=turn["begin"]-rec["start"], end_ns=turn["end"]-rec["start"],
                        ns=detail.get("ns"), wall_ns=detail.get("wall_ns"),
                        body_sha=detail.get("body"), size=detail.get("size"),
                        native_rows=result.get("id_rows", result.get("owned_rows")),
                        http_status=result.get("http_status"), worker_exit=result.get("worker_exit"),
                        aborted=int(result["aborted"]) if "aborted" in result else None)
            if state == "ok":
                p.check(evidence.unpack(turn["body"], p.LIMITS["max_bytes"]) == p.engine_body(job["case"]),
                        "new serialization needs independent review")
        calls.append(call)
    return {k:w.get(k) for k in c.WORK}, [{k:r.get(k) for k in c.CALL} for r in calls]


def sanitize(meta, workers):
    """Keep fixed classifications. Commit to every other diagnostic with its digest."""
    if meta["drift"] is not None:
        meta["drift"] = p.sha(p.wire(meta["drift"]))
    safe = {"unexpected worker exit", "retained scratch", "unexpected stderr after startup",
            "incomplete dispatch", "startup process accounting", "startup launch drift"}
    for w in workers:
        if w["errors"]:
            w["errors"] = [e if e in safe else "diagnostic-"+p.sha(p.wire(e)) for e in w["errors"]]


def same_boot(panels):
    """At normalization only. Never export a host identifier or absolute clock."""
    sessions = {}
    for raw, pin, close, _, _ in panels:
        root = Path(raw).resolve(strict=True)
        reg = p.read(member(root/"plan.json", 1 << 20), pin)
        final = p.read(member(root/"close.json", 1 << 20), close)
        start = p.read(member(root/"begin.json", 1 << 20), final["begin"])
        p.check(reg["host"]["boot"] == start["boot"] == final["boot"], "session changed boot")
        sessions[reg["panel"]] = reg,start["tick"],final["tick"]
    p.check(set(sessions) == set("ABCD"), "four sessions required")
    for earlier,later in zip("ABC","BCD",strict=True):
        a,b = sessions[earlier][0], sessions[later][0]
        p.check(sessions[earlier][2] < sessions[later][1] and a["host"] == b["host"]
                and a["snapshot"] == b["snapshot"] and a["builds"]["candidate"] == b["builds"]["candidate"],
                "overlap or different boot, snapshot or candidate")


def load(directory, pin, close, audited, report_sha):
    root = directory.resolve(strict=True)
    reg = p.read(member(root/"plan.json", 1 << 20), pin)
    meta = plan(reg, pin)
    final = p.read(member(root/"close.json", 1 << 20), close)
    first = p.read(member(root/"begin.json", 1 << 20), c.digest(final["begin"]))
    p.check(pin == first["reg"] == final["reg"] and first["exclusive"] is True
            and reg["host"]["boot"] == first["boot"]
            and final["boot"] == (first["boot"] if final["drift"] is None else None), "envelope")
    meta.update(begin=final["begin"], close=close, ledger=final["ledger"], report=report_sha,
                elapsed_ns=final["tick"]-first["tick"], drift=final["drift"])
    raw = member(root/"index.jsonl", 4 << 20).read_bytes()
    p.check(p.sha(raw) == meta["ledger"], "ledger drift")
    workers, calls, slots = [], [], set()
    for job, line in zip(reg["jobs"], raw.splitlines(keepends=True), strict=True):
        entry = p.decode(line)
        p.check(p.wire(entry) == line and entry["slot"] == job["slot"], "ledger order")
        w, pair = extract(root, reg, job, entry, first["tick"])
        if w["state"] != "blocked":
            slots.add(evidence.folder(root,job).name)
        workers.append(w)
        calls.extend(pair)
    p.check(slots == {f.name for f in (root/"workers").iterdir()}, "worker coverage")
    report, ledger = c.rebuild(meta, workers, calls)
    previous = member(audited.resolve(strict=True)/"report.json", 32 << 20).read_bytes()
    p.check(p.sha(previous) == report_sha and p.wire(report) == previous and ledger == meta["ledger"],
            "original audit or ledger differs")
    if report["valid"]:
        meta.update(public_report=report_sha, public_ledger=ledger)
    else:
        sanitize(meta, workers)
        public_report, public_ledger = c.rebuild(meta, workers, calls)
        meta.update(public_report=p.sha(p.wire(public_report)), public_ledger=public_ledger)
    return meta, workers, calls
