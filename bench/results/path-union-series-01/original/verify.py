"""Offline replay of both complete historical captures. No runner, engine or socket required."""

import argparse
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from packet import HERE, LOCK, PROFILES, check, decode, index, load, sha
from metrics import Ledger, Tables
from truth import BASE, PANEL, response, validate

VERSION = "union-return-342-v1"
BINS = {"ids": "wdbench-ids", "http": "triplelight"}
MODE = {"C": "compact", "P": "packed"}
SIZES = {"small": 835, "expanded": 6547, "control": 49161, "pressure": 49161}


def assignment(cases, ordinary):
    jobs = []
    for block in range(13 if ordinary else 1):
        if block:
            order = sorted(
                PANEL, key=lambda q: sha(f"{VERSION}:{(block - 1) // 2}:{q}"), reverse=block % 2 == 0
            )
            arms = ("SUCP", "UPSC", "PCUS", "CSPU")[(block - 1) % 4]
        else:
            order = sorted(cases)
            arms = "SPUC"
        for api in ("ids", "http") if block % 2 else ("http", "ids"):
            for a in arms if api == "ids" else arms[::-1]:
                jobs.append(dict(name=f"{len(jobs) + 1:03}", api=api, arm=a, block=block, order=order))
    return jobs


def controls(scratch, job=None):
    e = dict(
        LC_ALL="C",
        PATH="/usr/bin:/bin",
        RAYON_NUM_THREADS="1",
        TMPDIR=scratch,
        TRIPLELIGHT_HOST="127.0.0.1",
        TRIPLELIGHT_SCRATCH_DIR=scratch,
    )
    if job:
        if job["arm"] in MODE:
            e["TL_PATH_UNION"] = MODE[job["arm"]]
        if not job["block"]:
            e["TL_PATH_UNION_TRACE"] = "1"
    return e


def trace(job, case, name, raw, budget):
    mode = MODE.get(job["arm"])
    policy = case["policy"] if not job["block"] and mode else "off"
    if policy == "off" or (policy == "observe" and not raw):
        check(not raw, "unexpected activation")
        return None
    keys = (
        "mode status arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
    )
    fields = raw.removeprefix("DIAGONAL342 ").strip().split(" ")
    event = {}
    for k, field in zip(keys, fields, strict=True):
        key, value = field.split("=")
        check(k == key, "trace label")
        event[k] = value if k in ("mode", "status") else int(value)
    check(raw == "DIAGONAL342 " + " ".join(f"{k}={v}" for k, v in event.items()) + "\n", "marker framing")
    stats = case["stats"]
    if name == "selective":
        stats = dict(arms=2, candidates=5, rows=5)
    check(
        stats
        and mode == event["mode"]
        and stats["arms"] == event["arms"]
        and stats["candidates"] == event["candidates"],
        "activation",
    )
    n = event["candidates"]
    width = 28 if mode == "packed" else 20
    check(event["scc_bytes"] == width * n and all(event[k] >= 0 for k in keys[2:]), "array payload")
    if event["status"] == "accepted":
        check(event["rows"] == stats["rows"] and (width + 8) * n <= budget << 20, "accepted capacity")
        if n:
            check(event["fill_seeks"] == event["count_seeks"] > 0, "two domain passes")
        else:
            check(event["fill_seeks"] == event["edge_seeks"] == event["order_seeks"] == 0, "empty domain")
    else:
        check(
            event["status"] == "declined"
            and policy == "pressure"
            and (width + 8) * n > budget << 20
            and event["rows"] == event["fill_seeks"] == event["edge_seeks"] == event["order_seeks"] == 0,
            "refusal boundary",
        )
    return event


def sample(job, row, case, event, bodies, validated):
    rec = row["record"]
    clock = job["api"] + "_ns"
    check(0 < rec[clock] <= row["end_ns"] - row["start_ns"], "clock nesting")
    count = "-"
    expected = {"status": rec["status"], clock: rec[clock]}
    good = rec["status"] == "ok"
    if good:
        key = (row["case"], row["body"])
        if key not in validated:
            answer = bodies[row["body"]]
            check(sha(answer) == row["body"], "answer bytes")
            validated[key] = response(case, answer)
        count = validated[key]
        if job["api"] == "ids":
            expected["id_rows"] = count
    else:
        check(
            rec["status"] == "memory_limit" and case["policy"] == "pressure" and row["body"] is None,
            "recorded failure",
        )
        if job["api"] == "http":
            expected["http_status"] = 503
    check(
        expected == rec
        and row["score"]
        == dict(admissible=True, correct=good, event=event, verdict="match" if good else "memory_limit"),
        "record or verdict",
    )
    return count


def session(files, base, job, pin, plan, cases, ledger, original, store, previous, bodies, validated):
    d = base + job["name"] + "/"
    committed = d.removeprefix("trial/")
    start = decode(files[d + "launch.json"])
    end = decode(files[d + "receipt.json"])
    log, lines = files[d + "stderr"], files[d + "samples.jsonl"]
    check(start["pin"] == pin and start["job"] == job, "schedule or pin")
    check(
        sha(lines) == end["samples_sha"] == original[committed + "samples.jsonl"]
        and end["log_sha"] == original[committed + "stderr"],
        "session commitments",
    )
    check(
        end["admissible"]
        and end["safe"]
        and not end["forced"]
        and end["pid"] > 0
        and end["peak_rss_bytes"] > 0
        and min(end["system_s"], end["user_s"]) >= 0,
        "process",
    )
    api = job["api"]
    exe = plan["binaries"]["stock" if job["arm"] == "S" else "patch"][api]["path"]
    memory = plan["config"]["memory_mib"]
    offset = end["initial_stderr"]
    if api == "ids":
        argv = [exe, store, "32", "10", str(memory), "100000", "33554432"]
        check(offset == 0 and start["port"] is None and end["rc"] == 0, "pipe startup and EOF")
    else:
        port = start["port"]
        argv = [
            exe,
            "serve",
            store,
            str(port),
            "--disk",
            "--no-stats",
            "--cache-mb=32",
            f"--query-memory-mb={memory}",
            "--query-timeout=10",
        ]
        check(
            1024 <= port <= 65535
            and end["rc"] == -15
            and log[:offset].startswith("opened disk snapshot " + store + " in ")
            and log[:offset].endswith(
                f"optimizer statistics: off\nserving SPARQL at http://127.0.0.1:{port}/sparql\n"
            ),
            "HTTP process",
        )
    check(
        start["argv"] == argv
        and start["env"] == controls(store.removesuffix("/store") + "/" + job["name"] + "/scratch", job),
        "launch policy",
    )
    ledger.worker(job, end["peak_rss_bytes"])
    cursor = end["ready_ns"]
    check(previous < start["enter_ns"] < cursor, "overlap")
    phases = ("first", "repeat") if job["block"] else ("diagnostic",)
    roster = [(phase, name) for phase in phases for name in job["order"]]
    check(len(roster) == end["attempted"] and log.isascii(), "session length")
    for (phase, name), line in zip(roster, lines.splitlines(keepends=True), strict=True):
        row = decode(line)
        check(
            (row["phase"], row["case"]) == (phase, name) and cursor < row["start_ns"] < row["end_ns"],
            "query assignment",
        )
        cursor = row["end_ns"]
        stop = row["stderr_end"]
        check(offset <= stop <= len(log), "event offset")
        case = cases[name]
        event = trace(job, case, name, log[offset:stop], memory)
        offset = stop
        count = sample(job, row, case, event, bodies, validated)
        ledger.add(job, phase, name, row, event, end["peak_rss_bytes"], count)
    check(cursor < end["leave_ns"] and offset == len(log), "session end")
    return end["leave_ns"]


def setup(files, base, start, plan, original):
    output = start["output"]
    store = output + "/store"
    env = controls(output + "/scratch")
    command = plan["binaries"]["stock"]["http"]["path"]
    build = [
        command,
        "build-disk",
        start["plan"] + "/graph.nt",
        store,
        "--parallel-load=1",
        "--build-external",
        "--orders=4",
    ]
    verify = [command, "verify", store, "--cache-mb=32", "--scratch=" + output + "/scratch"]
    for step, argv in (("build", build), ("verify", verify)):
        check(
            decode(files[base + step + ".launch"]) == dict(argv=argv, env=env)
            and decode(files[base + step + ".json"]) == dict(rc=0),
            "snapshot command",
        )
    snap = decode(files[base + "snapshot.json"])
    check(snap == decode(files[base + "snapshot-after.json"]) and len(snap) == 6, "snapshot verification")
    for name, meta in snap.items():
        check(
            meta["sha"] == original[base.removeprefix("trial/") + "store/" + name]
            and f"{name} {meta['bytes']} bytes\n" in files[base + "verify.stdout"],
            "snapshot file",
        )
    return store


def kit(n, files):
    data = files["registration/kit.sha"]
    variant = HERE / ("pilotkit" if n == "01" else "strictkit")
    check(data == (variant / "SHA256SUMS").read_text(), "kit pins")
    for path, h in index(data).items():
        src = variant / path if (variant / path).is_file() else HERE / "strictkit" / path
        check(sha(src.read_bytes()) == h, "acquisition code " + path)
    return index(data)


def profile(n, files, name, tables, previous, kitpins, source):
    path = f"registration/{name}/"
    base = f"trial/{name}/run/"
    disk = base.removesuffix("run/")
    pin = files[path + "pin"].strip()
    reg = index(files["registration.sha"])
    plan = decode(files[path + "plan/plan.json"])
    raw = files[path + "plan/cases.json"]
    cases = decode(raw)
    unscored = name in ("control", "pressure")
    graph = files["registration/" + ("control" if unscored else name) + "/plan/graph.nt"]
    config = dict(
        scale=8 if name == "expanded" else 1,
        pressure=32768 if unscored else 0,
        cycles=0 if unscored else 3,
        timeout=10,
        memory_mib=1 if name == "pressure" else 64,
        cache_mib=32,
        threads=1,
    )
    check(
        plan["config"] == config and plan["kit"] == kitpins and plan["version"] == VERSION,
        "frozen controls",
    )
    check(
        pin == reg[name + "/plan/plan.json"] and plan["rows"] == 100000 and plan["bytes"] == 33554432,
        "limits",
    )
    check(
        plan["graph"] == reg[name + "/plan/graph.nt"] == sha(graph)
        and plan["cases"] == sha(raw)
        and plan["triples"] == graph.count("\n") == SIZES[name],
        "graph and cases",
    )
    if name == "pressure":
        check(raw == files["registration/control/plan/cases.json"], "same control questions")
    else:
        validate(graph, n, cases)
    check(
        len(cases) == (18 if unscored else 27) and plan["schedule"] == assignment(cases, not unscored),
        "jobs",
    )
    if not unscored:
        check(PANEL == {q for q, case in cases.items() if case["group"]}, "timed panel")
    start = decode(files[base + "start.json"])
    end = decode(files[base + "final.json"])
    root = start["output"].split("/", 1)[0]
    check(
        re.fullmatch("ROOT_+", root)
        and start["plan"] == root + f"/registration{n}/{name}/plan"
        and start["output"] == root + f"/trial{n}/{name}/run",
        "normalized run root",
    )
    bins = index(files["registration/release.sha"])
    for flavor, folder in (("stock", "base"), ("patch", "patch")):
        for api, target in BINS.items():
            rel = f"{folder}/release/{target}"
            check(
                plan["binaries"][flavor][api] == dict(sha=bins[rel], path=root + "/release01/" + rel),
                "binary pin",
            )
    for api in BINS:
        check(
            plan["binaries"]["stock"][api]["sha"] != plan["binaries"]["patch"][api]["sha"], "sham ambiguity"
        )
    check(
        files[disk + "run.rc"] == "0\n"
        and not files[disk + "run.err"]
        and files[disk + "run.log"] == files[base + "final.json"],
        "capture status",
    )
    check(
        start["pin"] == end["pin"] == pin
        and end["attempted"] == end["assigned"] == plan["assigned"]
        and end["closed"] == len(plan["schedule"])
        and end["admissible"]
        and end["rechecked"],
        "receipt",
    )
    check(
        start["host"]["utc"] < end["host"]["utc"]
        and {**start["host"], "utc": end["host"]["utc"]} == end["host"],
        "host",
    )
    for v in ("3.12", "3.14"):
        stem = f"replay/python{v}-{name}"
        check(files[stem + ".rc"] == "0\n" and not files[stem + ".err"], "earlier replay")
    report = decode(files[f"replay/python3.12-{name}.json"])
    check(
        report["valid"]
        and not report["unsafe"]
        and report["pin"] == pin
        and report["closed"] == end["closed"],
        "recorded replay",
    )
    store = setup(files, base, start, plan, source)
    bodies = {
        k.removeprefix(base + "bodies/"): v for k, v in files.items() if k.startswith(base + "bodies/")
    }
    validated = {}
    ledger = Ledger(LOCK[n][0], name, tables)
    for job in plan["schedule"]:
        previous = session(
            files, base, job, pin, plan, cases, ledger, source, store, previous, bodies, validated
        )
    check({b for _, b in validated} == bodies.keys(), "unconsumed answer")
    ledger.finish(plan, report)
    return previous


def audit():
    tables = Tables()
    previous = 0
    baseline = {}
    for n in LOCK:
        files = load(n)
        kitpins = kit(n, files)
        source = index(files["replay/source.sha"])
        for key, raw in files.items():
            if key in ("registration/boot", "registration/release.sha") or key.endswith(
                ("/cases.json", "/graph.nt")
            ):
                same = sha(raw.replace(BASE[n], ""))
            elif key.endswith("/plan.json"):
                plan = decode(raw)
                same = {
                    k: plan[k]
                    for k in ("config", "schedule", "binaries", "assigned", "triples", "bytes", "rows")
                }
            else:
                continue
            if n == "01":
                baseline[key] = same
            else:
                check(baseline.pop(key) == same, "namespace bijection or campaign controls")
        for name in PROFILES:
            previous = profile(n, files, name, tables, previous, kitpins, source)
        del files
    check(not baseline, "paired campaigns")
    return dict(tables.render())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", choices=["summary", "arms", "contrasts", "regressions", "diagnostics"])
    args = parser.parse_args()
    tables = audit()
    for name, text in tables.items():
        check(text == (HERE / (name + ".tsv")).read_text(), "stale " + name)
    if args.show:
        print(tables[args.show], end="")
    else:
        print(
            "Verified both registrations, 448 sessions and 9,888 observations, including all 36 pressure refusals."
        )


if __name__ == "__main__":
    main()
