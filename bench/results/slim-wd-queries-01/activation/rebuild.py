"""Offline custodian replay. Requires the original sealed kit and private archive."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r  # noqa: E402
from replay import require  # noqa: E402

KIT = "e16b0aaf7e5ac35154bf902bd4fe8bf10aabde50ad3164021fd372d6fa5feafd"
REGISTERED = "7573cb318a396d2d04f3929a475b6f25f3953223e20cbf0d2754ae9960af0881"
PLAN = "5a2dcaffa27869b963db3d10d5bf0da3a4d298391fbaf9f94734c46068913890"
FINAL = "7508b9babea75c8c5199893399ef2817ee0500ae7ce95f32a5efc19f55f1adf2"
AUDITED = "d8640c2173c293755a31cca1f579eef0d49d8c271faed7043cbcd1741ca8cd6e"
BINARIES = {
    "embedded": "4d40df72c2b4523d17f0ec5e189831ce43db3b64b3cad64a405f2612d4c3871b",
    "http": "c9bd904399e8d1540096c0d9f770848d54696842390dc3cba0008999c72b3012",
}


def check_file(path, digest):
    require(
        path.is_file() and not path.is_symlink() and sha256(path.read_bytes()).hexdigest() == digest,
        "untrusted input",
    )


def check_manifest(path, digest):
    check_file(path, digest)
    files = {path}
    for line in path.read_text("ascii").splitlines():
        pin, rel = line.split("  ", 1)
        target = path.parent / rel
        if target.name == "SHA256SUMS":
            files.update(check_manifest(target, pin))
        else:
            check_file(target, pin)
            files.add(target)
    return files


def audit(kit, archive, scratch):
    for base in (kit, archive):
        require(base.is_dir() and not any(p.is_symlink() for p in base.rglob("*")), "input link")
    require(
        check_manifest(kit / "SHA256SUMS", KIT) == {p for p in kit.rglob("*") if p.is_file()},
        "extra files in kit",
    )
    check_manifest(archive / "REGISTERED", REGISTERED)
    check_manifest(archive / "AUDITED", AUDITED)
    check_file(archive / "plan.json", PLAN)
    check_file(archive / "raw/final.json", FINAL)
    # Only invoke the pinned offline analyzer. Its temporary private records stay inside scratch.
    with TemporaryDirectory(dir=scratch) as tmp:
        dest = Path(tmp) / "analysis"
        command = [
            sys.executable,
            "-IBS",
            "-Werror",
            kit / "protocol/protocol.py",
            "--cold",
            kit / "cold",
            "--panel",
            kit / "slimwd330",
            "analyze",
            "--plan",
            archive / "plan.json",
            "--pin",
            PLAN,
            "--results",
            archive / "raw",
            "--seal",
            FINAL,
            "--output",
            dest,
        ]
        subprocess.run(command, check=True, capture_output=True, cwd=tmp)
        for name in ("ledger.jsonl", "summary.json"):
            require(
                (dest / name).read_bytes() == (archive / "analysis" / name).read_bytes(), "audit drift"
            )


def read(path):
    return json.loads(path.read_bytes())


def lines(path):
    return list(map(json.loads, path.read_bytes().splitlines()))


def unique_fields(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate wire field")
    return result


def deltas(log, plan, worker, hashes):
    """Decode the counter stream again independently of the kit and match its request boundaries."""
    mode, api = plan["mode"], worker["api"]
    enabled = mode == "reuse"
    diag, env = plan["diagnostic"], worker["env"]
    run = 2 * diag["run"] + (api == "http")
    require(
        env["TL_SLIM_DIAG"] == str(run)
        and env["TL_SLIM_SUMMARY"] == "1"
        and env.get("TL_SLIM_RANGES") == ("1" if enabled else None),
        "worker setting",
    )
    tag = b"slimdiag330 "
    events = []
    for line in log.splitlines(keepends=True):
        if tag in line:
            require(line.startswith(tag) and line.endswith(b"\n") and len(line) <= 4096, "bad marker")
            events.append(json.loads(line[len(tag) :], object_pairs_hook=unique_fields))
    require(len(events) == worker["diagnostic_events"] == len(hashes) > 0, "missing markers")
    instance = events[0]["instance"]
    require(instance > 0, "missing POS index")
    common = dict(
        api=api,
        run=run,
        pid=worker["pid"],
        instance=instance,
        magic="TLSDIR03",
        footer=bytes.fromhex(diag["manifest"])[106:138].hex(),
        rows=1253567798,
        enabled=enabled,
        requested=enabled,
        opens=1,
        overlap=False,
        panicked=False,
        detail="summary",
    )
    prior, result = [0] * len(r.COUNTERS), []
    for seq, (event, digest) in enumerate(zip(events, hashes, strict=True)):
        after = event["after"]
        expected = dict(common, seq=seq, query_sha256=digest, before=prior, after=after)
        require(
            json.dumps(event, sort_keys=True) == json.dumps(expected, sort_keys=True),
            "event scope or gap",
        )
        require(all(type(x) is int and 0 <= x < 2**64 for x in after), "invalid counter")
        delta = {k: b - a for k, a, b in zip(r.COUNTERS, prior, after, strict=True)}
        r.check_vector(delta, enabled)
        result.append(delta)
        prior = after
    return result


def worker_data(folder, plan, assignment, api, hashes):
    report = read(folder / api / "worker.json")
    verify = assignment["verification"]
    counted = verify["counters"][api]
    status = assignment["diagnostics"]["workers"]["cold/" + api]
    cold = next(v for v in assignment["residency"] if v["api"] == api)
    require(
        report["api"] == api
        and report["stage"] == "finished"
        and report["mode"] == plan["mode"]
        and all(status[f] == report[f] for f in status)
        and report["signals"] == (["SIGTERM"] if api == "http" else [])
        and not report["timed_out_slots"],
        "worker status",
    )
    ds = deltas((folder / api / "stderr").read_bytes(), plan, report, hashes)
    require(
        len(ds) == cold["diagnostic_events"] == report["completed"] == counted["events"]
        and counted["startup"] == cold["startup"]
        and cold["phase"] == "cold",
        "scope drift",
    )
    worker = dict(
        requested=int(counted["requested"]),
        enabled=int(counted["enabled"]),
        start_pages=cold["resident_at_start_pages"],
        service_exit=assignment["diagnostics"]["rc"],
        worker_exit=status["exit"],
        sigterm=int("SIGTERM" in status["signals"]),
        worker_ok=int(report["ok"]),
        timeout=int(status["timeout"]),
        errors=len(status["errors"]),
        events=len(ds),
    )
    return worker, ds


def collect(archive, suite, arm, assignment, summary, workers, vectors, streams):
    n = r.SIZES[suite]
    aid = f"{suite}-00-{2 + r.ARMS.index(arm)}-{arm}"
    folder = archive / "raw" / aid / "service/arm/cold"
    plan, index = read(folder / "plan.json"), lines(folder / "index.jsonl")
    verify = assignment["verification"]
    checks = verify["phases"]["cold"]
    require(
        assignment["id"] == aid
        and assignment["ok"]
        and assignment["started"]
        and verify["ok"]
        and checks["ok"]
        and checks["statuses"] == {"ok": 4 * n}
        and checks["block"] == 0
        and checks["verified_stream_sha256"] == summary["activation"][suite]["typed_stream_sha256"],
        "unverified assignment",
    )
    require(
        plan["mode"] == arm
        and plan["api_order"] == list(r.APIS)
        and plan["passes"] == list(r.PHASES)
        and plan["threads"] == 4
        and plan["cache_mib"] == 1024
        and plan["http_limit_mib"] == 32
        and plan["query_policy"]
        == dict(memory_mib=1024, optimizer_statistics=False, spill=True, timeout_s=60)
        and {k: x["sha256"] for k, x in plan["binaries"].items()} == BINARIES,
        "plan settings",
    )
    hashes = [item["sha256"] for item in plan["queries"]] * 2
    require(len(hashes) == 2 * n and len(index) == 4 * n, "incomplete schedule")
    for i, api in enumerate(r.APIS):
        key = suite, "0", arm, api
        workers[key], ds = worker_data(folder, plan, assignment, api, hashes)
        counted = verify["counters"][api]
        vectors[*key, "startup"] = dict(
            planned=0, ok=0, other=0, verified=0, rows=0, **counted["startup"]
        )
        for j, phase in enumerate(r.PHASES):
            stats = checks["sections"][api + "/" + phase]
            start = (2 * i + j) * n
            records = index[start : start + n]
            counts = Counter()
            for k, item in enumerate(records):
                seq = j * n + k
                require(
                    (
                        item["api"],
                        item["mode"],
                        item["pass"],
                        item["ordinal"],
                        item["query_sha256"],
                        item["http_status"],
                    )
                    == (api, arm, phase, k, hashes[seq], 200 if api == "http" else None),
                    "request identity",
                )
                streams[suite, arm, api, phase, k] = (hashes[seq], ds[seq])
                counts.update(ds[seq])
            require(dict(counts) == counted["phases"][phase], "counter disagreement")
            ok = sum(row["status"] == "ok" for row in records)
            vectors[*key, phase] = dict(**stats, ok=ok, other=n - ok, **counts)


def pair_outcomes(streams, ledger):
    outcomes = {}
    records = iter(ledger)
    for key in r.PAIRS:
        suite, _, api, phase = key
        census = Counter(dict.fromkeys(r.SCHEMA["outcomes.tsv"][2].split(), 0))
        for k in range(r.SIZES[suite]):
            (left, off), (right, on) = (streams[suite, arm, api, phase, k] for arm in r.ARMS)
            b = off["ReadBytes"] - on["ReadBytes"]
            c = off["ReadCalls"] - on["ReadCalls"]
            change = any(off[f] != on[f] for f in ("Pair", "Eligible"))
            expected = dict(
                suite=suite,
                block=0,
                api=api,
                phase=phase,
                ordinal=k,
                query_sha256=left,
                changed_shape=change,
                off=off,
                on=on,
                saved_B=b,
                saved_calls=c,
            )
            require(left == right and next(records, None) == expected, "ledger mismatch")
            census.update(
                pairs=1,
                shape_changes=int(change),
                decrease_B=max(b, 0),
                increase_B=max(-b, 0),
                decrease_calls=max(c, 0),
                increase_calls=max(-c, 0),
            )
            for f in ("Pair", "Eligible", "Hit"):
                census["with_" + f.lower()] += int(on[f] > 0)
            sign = "less" if b > 0 else "more" if b < 0 else "same"
            census[("hit_" if on["Hit"] else "nohit_") + sign] += 1
            census["hits_" + sign] += on["Hit"]
            census["calls_" + ("less" if c > 0 else "more" if c < 0 else "same")] += 1
        outcomes[key] = census
    require(next(records, None) is None, "extra ledger records")
    return outcomes


def extract(archive):
    summary = read(archive / "analysis/summary.json")
    require(
        summary["ok"]
        and not summary["errors"]
        and summary["scheduled"] == 2528
        and summary["plan"] == PLAN
        and summary["purpose"] == "diagnostic-only",
        "summary",
    )
    workers, vectors, streams = {}, {}, {}
    assignments = iter(summary["assignments"])
    for suite, n in r.SIZES.items():
        require(
            summary["cohorts"][suite]
            == dict(
                nonzero_services=0,
                not_started=0,
                observed_workers=4,
                planned=8 * n,
                planned_workers=4,
                started=2,
                statuses={"ok": 8 * n},
                verified=8 * n,
                verified_arms=2,
                worker_timeouts=0,
            ),
            "cohort status",
        )
        for arm in r.ARMS:
            collect(archive, suite, arm, next(assignments), summary, workers, vectors, streams)
    require(next(assignments, None) is None, "extra assignments")
    outcomes = pair_outcomes(streams, lines(archive / "analysis/ledger.jsonl"))
    tables = {"workers.tsv": workers, "vectors.tsv": vectors, "outcomes.tsv": outcomes}
    r.replay(tables)
    return {name: r.encode(name, data) for name, data in tables.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("kit", "archive", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    kit, archive, out = (p.resolve() for p in (args.kit, args.archive, args.output))
    require(
        not out.exists()
        and not args.output.is_symlink()
        and out.parent.is_dir()
        and not any(out.is_relative_to(p) for p in (kit, archive, r.HERE)),
        "output must be fresh and separate",
    )
    audit(kit, archive, out.parent)
    raw = extract(archive)
    report = r.verify(raw)
    require(all((r.HERE / f).read_bytes() == data for f, data in raw.items()), "publication drift")
    out.mkdir(mode=0o700)
    for name, data in raw.items():
        with (out / name).open("xb") as handle:
            handle.write(data)
    print(report)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Private replay failed. Check pins, input completeness and output location."
        ) from None
