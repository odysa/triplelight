"""Validate both answer and performance evidence without launching the database."""

import argparse
from collections import Counter
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "evidence/synthetic"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "evidence/independent"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from packet import (
    HERE,
    DATA,
    INDEX,
    study,
    PROFILES,
    answers,
    check,
    decode,
    encode,
    integrity,
    listing,
    load,
    sha,
)
from metrics import Tables, Summary
import captures
import check as reference
import suite
import accounting
import protocol


def positive(n):
    return type(n) is int and n > 0


def body_index(packet):
    bodies = captures.decode(packet["bodies"])
    errors = captures.decode(packet["errors"])
    check(not (bodies.keys() & errors.keys()), "mixed answer and error")
    return bodies, errors


def sample(job, case, row, segment, budget, receipt, bodies, errors, checked):
    rec, code = row["record"], row["body"]
    api = job["api"]
    key, phase = row["case"], row["phase"]
    native = api + "_ns"
    check(positive(rec[native]) and rec[native] <= row["end_ns"] - row["start_ns"], "native clock")
    event = accounting.marker(job, case, segment, budget)
    clean = not segment if not event else re.fullmatch(rb"DIAGONAL342 [a-z_0-9 =]+\n", segment)
    check(clean, "unexpected diagnostic bytes")
    count = "-"
    ok = rec["status"] == "ok"
    record = {native: rec[native], "status": rec["status"]}
    if ok:
        count = len(case["expected"])
        if api == "ids":
            record["id_rows"] = count
        if (key, code) not in checked:
            check(
                code in bodies and suite.check(case, bodies[code], rec.get("id_rows")) == "match",
                "body bag and order",
            )
            checked.add((key, code))
    else:
        check(
            rec["status"] == "memory_limit" and code is None and case["policy"] == "pressure",
            "invalid refusal",
        )
        if api == "http":
            failure = rec.get("failure_body")
            check(failure in errors, "missing HTTP error bytes")
            captures.http_failure("memory_limit", 503, errors[failure])
            record.update(http_status=503, failure_body=failure)
    verdict = "match" if ok else rec["status"]
    score = dict(verdict=verdict, correct=ok, admissible=True, event=event)
    check(encode(rec) == encode(record) and encode(score) == encode(row["score"]), "raw verdict")
    expected = [
        job["name"],
        phase,
        key,
        rec["status"],
        code,
        rec.get("id_rows"),
        rec.get("http_status"),
        verdict,
        ok,
        event,
        rec.get("failure_body"),
        True,
    ]
    check(encode(receipt) == encode(expected), "independent call linkage")
    diagnostic = dict(
        job=job["name"],
        api=api,
        arm=job["arm"],
        phase=phase,
        case=key,
        status=rec["status"],
        verdict=verdict,
        event=event,
        payload=accounting.search(event),
        interpretation=accounting.interpretation(event),
    )
    return count, diagnostic


def run_worker(files, job, seal, plan, start, clock, receive):
    d = "run/" + job["name"] + "/"
    out = Path(start["output"])
    launch = decode(files[d + "launch.json"])
    end = decode(files[d + "receipt.json"])
    check(launch["job"] == job and launch["pin"] == start["pin"], "worker enrollment")
    check(
        launch["argv"] == protocol.launch(plan, job, out, launch["port"])
        and launch["env"] == protocol.environment(plan, out / job["name"] / "scratch", job),
        "worker controls",
    )
    log = files[d + "stderr"]
    raw = files[d + "samples.jsonl"]
    check(
        [job["name"], sha(raw), end["log_sha"]] == seal[:3] and sha(raw) == end["samples_sha"],
        "worker seals",
    )
    check(
        end["safe"]
        and end["admissible"]
        and end["forced"] is False
        and "error" not in end
        and "pid" not in end
        and positive(end["peak_rss_bytes"])
        and min(end["user_s"], end["system_s"]) >= 0,
        "worker end",
    )
    check(clock < launch["enter_ns"] < end["ready_ns"], "overlapping worker")
    clock = end["ready_ns"]
    offset = end["initial_stderr"]
    check(
        log.isascii() and 0 <= offset <= len(log) and "DIAGONAL342" not in log[:offset], "stderr offsets"
    )
    if job["api"] == "ids":
        check(offset == 0 and end["rc"] == 0, "ID process")
    else:
        check(
            end["rc"] == -15
            and log[:offset].startswith(f"opened disk snapshot {out}/store in ")
            and log[:offset].endswith(
                f"optimizer statistics: off\nserving SPARQL at http://127.0.0.1:{launch['port']}/sparql\n"
            ),
            "HTTP process",
        )
    lines = raw.splitlines(keepends=True)
    check(len(lines) == end["attempted"], "attempt count")
    for (phase, key), line in zip(captures.assignments(job), lines, strict=True):
        row = decode(line)
        check(
            (row["phase"], row["case"]) == (phase, key) and clock < row["start_ns"] < row["end_ns"],
            "query order",
        )
        pos = row["stderr_end"]
        check(offset <= pos <= len(log), "trace position")
        receive(row, log[offset:pos].encode(), end["peak_rss_bytes"])
        offset, clock = pos, row["end_ns"]
    check(offset == len(log) and clock < end["leave_ns"], "unassigned log or clock")
    return end["peak_rss_bytes"], end["leave_ns"]


def setup(name, files, plan, start, source):
    output = Path(start["output"])
    directory = Path(start["plan"])
    root = output.parts[0]
    check(
        re.fullmatch("ROOT_+", root)
        and str(output) == f"{root}/matrix{study(name)}/{name}/run"
        and str(directory) == f"{root}/matrix{study(name)}/{name}/plan",
        "redacted roots",
    )
    binaries = listing((DATA / "release01/SHA256SUMS").read_bytes())
    for label, build in (("stock", "base"), ("patch", "patch")):
        for api, exe in protocol.APIS.items():
            rel = f"{build}/release/{exe}"
            check(
                plan["binaries"][label][api] == dict(path=f"{root}/release01/{rel}", sha=binaries[rel]),
                "binary",
            )
    for step in ("build", "verify"):
        argv = protocol.setup(plan, directory / "graph.nt", output, step)
        check(
            decode(files[f"run/{step}.launch"])
            == dict(argv=argv, env=protocol.environment(plan, output / "scratch"))
            and decode(files[f"run/{step}.json"]) == {"rc": 0},
            "build and verify",
        )
    snap = decode(files["run/snapshot.json"])
    check(len(snap) == 6 and snap == decode(files["run/snapshot-after.json"]), "snapshot drift")
    for key, info in snap.items():
        check(
            info["sha"] == source["run/store/" + key]
            and f"{key} {info['bytes']} bytes\n" in files["run/verify.stdout"],
            "snapshot receipt",
        )
    end = decode(files["run/final.json"])
    check(
        files["run.log"] == files["run/final.json"]
        and not files["run.err"]
        and files["run.rc"] == "0\n",
        "collector",
    )
    check(
        start["pin"] == end["pin"]
        and end["assigned"] == end["attempted"] == plan["assigned"]
        and end["closed"] == len(plan["schedule"])
        and end["admissible"]
        and end["rechecked"]
        and not end["comparison_errors"],
        "final",
    )
    check(
        start["host"]["utc"] < end["host"]["utc"]
        and end["host"] == {**start["host"], "utc": end["host"]["utc"]},
        "host",
    )


def profile(name, files, model, packet, independent, source, index, recorded, tables, clock):
    plan = decode(files["plan/plan.json"])
    cases = decode(files["plan/cases.json"])
    start = decode(files["run/start.json"])
    pin = source["plan/plan.json"]
    jobs = reference.schedule(model, cases)
    reference.check_plan(plan, model, jobs)
    check(
        start["pin"] == packet["plan"] == pin == index["plans"][name]
        and plan["binaries"] == index["binaries"]
        and files["pin"] == pin + "\n"
        and plan["kit"] == protocol.manifest(),
        "registration",
    )
    check(
        plan["graph"] == source["plan/graph.nt"] == model["graph_sha256"]
        and plan["cases"] == sha(files["plan/cases.json"]) == model["cases_sha256"],
        "data pins",
    )
    check(
        packet["profile"] == model
        and packet["schedule"] == sha(encode(jobs))
        and not packet["issues"]
        and independent["packet_sha256"] == sha(encode(packet))
        and independent["profile"] == name
        and independent["admission"]
        and not independent["profile_issues"],
        "answer enrollment",
    )
    setup(name, files, plan, start, source)
    old = decode(files["report.json"])
    check(
        old["valid"]
        and not old["unsafe"]
        and old["pin"] == pin
        and old["closed"] == len(jobs)
        and old["comparison_errors"] == [],
        "earlier replay",
    )
    bodies, errors = body_index(packet)
    used_errors = set()
    checked = set()
    summary = Summary(name, tables, cases)
    calls = iter(packet["rows"])
    for job, seal in zip(jobs, packet["workers"], strict=True):
        src = f"run/{job['name']}/"
        captures.treatment(job, plan, decode(files[src + "launch.json"]), pin, start["output"])
        for h, rel in zip(
            seal[1:], ("samples.jsonl", "stderr", "launch.json", "receipt.json"), strict=True
        ):
            key = src + rel
            check(h == source.get(key, sha(files[key])), "original worker hashes")

        def receive(row, segment, peak):
            if "failure_body" in row["record"]:
                used_errors.add(row["record"]["failure_body"])
            n, event = sample(
                job,
                cases[row["case"]],
                row,
                segment,
                model["memory_mib"],
                next(calls, None),
                bodies,
                errors,
                checked,
            )
            summary.add(job, row, peak, n, event)

        peak, clock = run_worker(files, job, seal, plan, start, clock, receive)
        summary.worker(job, peak)
    check(
        next(calls, None) is None
        and used_errors == errors.keys()
        and bodies.keys() == {body for _, body in checked},
        "extra call or body",
    )
    check(not accounting.compare_markers(summary.events), "probe disagreement")
    check(accounting.probe_deltas(summary.events) == old["probe_deltas"], "pair order or delta")
    totals = summary.finish(old, independent)
    check(
        totals["assigned"] == model["assigned"] == independent["summary"]["attempted"],
        "profile completeness",
    )
    check(
        recorded
        == dict(
            name=name,
            assigned=model["assigned"],
            coverage=old["coverage"],
            rc=0,
            timing_evidence=old["timing_evidence"],
            valid=True,
        ),
        "registered summary",
    )
    return clock, totals


def replay(full=False):
    reports = integrity()
    tables = Tables()
    clock = 0
    for key, names in PROFILES.items():
        other = key == "02"
        index = reference.registration_index(DATA / f"matrix{key}/registration.json", INDEX[key], other)
        checks = reference.profiles(other)
        models = reference.panels(adversary=other) if full else None
        accepted = decode((DATA / f"truth{key}.json").read_bytes())
        results = Counter()
        if full:
            sealed = DATA / "independent" / ("adversary.json" if other else "preflight.json")
            check(
                encode(reference.preflight(adversary=other)) == sealed.read_bytes(), "preflight changed"
            )
        for name, model, answer in zip(names, checks, accepted, strict=True):
            files, source = load(name)
            archive = answers(DATA, name)
            if full:
                recomputed = captures.evaluate(archive, next(models), index["plans"][name])
                check(encode(recomputed) == encode(answer), "independent SCC or ARQ replay")
            clock, counts = profile(
                name, files, model, archive, answer, source, index, reports[name], tables, clock
            )
            results.update(counts)
        counts = results["assigned"], results["matches"], results["refusals"]
        check(counts == ((2400, 2400, 0) if other else (8760, 8688, 72)), "historical totals")
    return tables.texts()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--full", action="store_true", help="also derive answer sets and graph witnesses")
    cli.add_argument("--show", choices=sorted(Tables().tables))
    cli.add_argument("--output", type=Path, help="write verified tables to a fresh directory")
    args = cli.parse_args()
    tables = replay(args.full)
    if args.output:
        args.output.mkdir()
    for name, text in tables.items():
        file = name + ".tsv"
        check(text.encode() == (HERE / file).read_bytes(), "stale table " + file)
        if args.output:
            (args.output / file).write_bytes(text.encode())
    if args.show:
        print(tables[args.show], end="")
    else:
        print(
            "Verified main 8,688 matches and 72 memory refusals. Adversary 2,400 matches. All 564 workers complete."
        )


if __name__ == "__main__":
    main()
