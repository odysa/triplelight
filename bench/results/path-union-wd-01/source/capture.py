"""Optional read-only checks for the authorized, pre-existing acquisition directory."""

from pathlib import PurePosixPath

from answers import ORACLE, ROWS, TYPED, bag, commitment, digest, need, packed, parse, pinned, typed
from history import COMMIT, decode, encode, table
from protocol import (API, CALLS, LIMITS, OBSERVATIONS, PHASES, POLICY, REGISTRATION,
                      expected, phase_fields, schedule, validate_calls)


def qualification(files, meta):
    source, compiled = meta["inputs"], meta["compiled"]
    need(digest(files["SOURCES"]) == compiled["sources"] and files["SOURCES"] == encode(compiled["files"]),
         "build receipts")
    for name, h in compiled["files"]:
        need(digest(files[name]) == h, "build file")
    kit = decode(files["KIT"])
    need(kit["base.tar"] == source["archive"] and kit["union.patch"] == source["patch"]
         and kit["study/SHA256SUMS"] == source["study_digest"], "input kit")
    for name, h in source["study"]:
        need(kit["study/" + name] == h, "study inputs")
    need(files["commit"] == (COMMIT + "\n").encode() and digest(files["commit"]) == kit["commit"],
         "revision")
    need(b"Ran 8 tests in " in files["check/kit.log"] and files["check/kit.log"].endswith(b"OK\n"),
         "harness qualification")
    for kind, passed in (("stock", 758), ("patch", 764)):
        need(digest(files[kind + ".sha"]) == source["manifests"][kind] == kit[kind + ".sha"], "sources")
        receipt = compiled["receipts"][kind]
        need(files[kind + "/COMPILED"] == encode(receipt), "build receipt contents")
        for name, h in receipt:
            if name not in API.values():
                need(digest(files[kind + "/" + name]) == h, "qualification receipt")
        log = files[kind + "/tests.log"]
        need(log.count(b"test result:") == 1 and
             f"test result: ok. {passed} passed; 0 failed; 15 ignored;".encode() in log, "executor tests")


def registration(files, meta):
    data = files["work01/plan.json"]
    need(digest(data) == REGISTRATION, "plan digest")
    plan = parse(data)
    need(digest(files["work01/frozen.json"]) == plan["frozen"] == meta["trial"]["frozen"] and
         plan["receipt"] == ORACLE and plan["kit"] == meta["inputs"]["study_digest"] and
         plan["private"] == table(meta["inputs"]["study"])["private/SHA256SUMS"], "graph and study")
    limits = plan["limits"].copy()
    limits["cpu_count"] = len(limits.pop("cpus"))
    need(limits == LIMITS and plan["policy"] == POLICY and plan["version"] == meta["trial"]["version"],
         "limits and policy")
    for name, binaries in plan["binaries"].items():
        for api, program in binaries.items():
            need(program["sha256"] == meta["compiled"]["builds"][name][api] and
                 program["path"].endswith("/" + name + "/" + API[api]), "program registration")
    snapshot = parse(files["work01/frozen.json"])
    graph = meta["trial"]["graph"]
    need(snapshot["graph"] == graph["variant"] == "derived-55-v1" and snapshot["boot_sha256"] == plan["boot"]
         and graph["triples"] == 1253567798 and snapshot["affinity"] == plan["limits"]["cpus"] and
         set(snapshot["hashes"]) == {"stock", "offsets"} and
         digest(packed(snapshot["hashes"]["stock"])) == graph["stock_inventory"], "frozen snapshot")
    for role, hashes in snapshot["hashes"].items():
        slot = snapshot["snapshots"][role]
        need(slot["triples"] == graph["triples"] and slot["manifest_sha256"] == hashes["MANIFEST"]
             and set(hashes) == {"MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo"},
             "snapshot coverage")
        for name in hashes:
            need(snapshot["handles"][role + "/" + name]["identity"] == snapshot["meta"][role]["files"][name],
                 "file identity")
    return plan, snapshot


def worker(plan, job, program, launch):
    scope = PurePosixPath(plan["work"]) / job["phase"] / job["id"] / "service"
    scratch, db = str(scope / "scratch"), str(scope / "db")
    env = dict(HOME=scratch, TMPDIR=scratch, TRIPLELIGHT_SCRATCH_DIR=scratch, LC_ALL="C", TZ="UTC",
               PATH="/usr/bin:/bin", RAYON_NUM_THREADS="4", TRIPLELIGHT_HOST="127.0.0.1")
    selected = POLICY[job["arm"]]
    if selected:
        env["TL_PATH_UNION"] = selected
    if job["phase"] != "timed":
        env["TL_PATH_UNION_TRACE"] = "1"
    port = launch["port"]
    if job["api"] == "ids":
        need(port is None, "unexpected listener")
        arguments = [db, "6144", "60", "1024", "100000", "33554432"]
    else:
        need(type(port) is int and 1024 <= port <= 65535, "listener")
        arguments = ["serve", db, str(port), "--disk", "--no-stats", "--cache-mb=6144",
                     "--query-memory-mb=1024", "--query-timeout=60"]
    need(launch == dict(port=port, env=env, argv=[program["path"], *arguments]), "worker command")


def supervisor(plan, job, command, until):
    props = ("MemoryMax=12G", "MemorySwapMax=0", "KillMode=control-group", "TimeoutStopSec=10",
             "LimitCORE=0", "UMask=0077", "CPUAffinity=0-7", "RuntimeMaxSec=520")
    unit = f"tl346-{REGISTRATION[:16]}-{job['phase']}-{job['id']}.service"
    argv = ["/usr/bin/systemd-run", "--user", "--wait", "--collect", "--pipe", "--quiet",
            "--service-type=exec", "--unit=" + unit]
    argv.extend(item for pair in (("-p", prop) for prop in props) for item in pair)
    script = PurePosixPath(plan["work"]).parent / "study" / "service.py"
    argv.extend([plan["python"], "-IBS", "-Werror", str(script), "--work", plan["work"], "--pin",
                 REGISTRATION, "--phase", job["phase"], "--id", job["id"], "--until", until])
    need(command == dict(unit=unit, argv=argv), "supervisor command")


def service(files, plan, snapshot, job, pins, proof):
    phase = job["phase"]
    base = "work01/" + phase + "/" + job["id"] + "/"
    manifest = files[base + "files.json"]
    need(digest(manifest) == proof, "service inventory")
    for name, detail in parse(manifest).items():
        payload = files[base + name]
        need(len(payload) == detail["bytes"] and digest(payload) == detail["sha256"], "service file")
    for name, h in pins.items():
        need(digest(files[base + name]) == h, "command file")
    command = parse(files[base + "launch.json"])["command"]
    supervisor(plan, job, command, files[phase + ".until"].decode().strip())
    process = parse(files[base + "process.json"])
    need(process["command"] == command and process["rc"] == 0, "service supervisor status")
    folder = base + "service/"
    evidence = lambda name: parse(files[folder + name + ".json"])
    program = plan["binaries"]["stock" if job["arm"] == "S" else "patch"][job["api"]]
    worker(plan, job, program, evidence("launch"))
    before, ready, admission = evidence("before"), evidence("ready"), evidence("admission")
    need(admission["handles"] == snapshot["handles"] and admission["meta"] == snapshot["meta"] and
         admission["proof"]["canary"] is True and admission["proof"]["inherited"] is True and
         admission["scanned"] == {"members": 12, "matches": 0} and not before["events"] and
         0 <= ready["ready_ns"] - evidence("spawn")["start_ns"] <= LIMITS["startup"] * 10**9, "admission")
    need(admission["boot"] == before["boot"] == plan["boot"] and
         before["check"]["resident_pages"] == {"stock": 0, "offsets": 0}, "boot or cold admission")
    for info in (admission, ready):
        group = info["cgroup"]
        need(info["no_new_privs"] == 1 and info["affinity"] == plan["limits"]["cpus"] and
             group["memory.max"] == str(LIMITS["cgroup_bytes"]) and group["memory.swap.max"] == "0",
             "service constraints")
    need(ready["executable"] == program["identity"], "live executable")
    exit_data, done = evidence("exit"), evidence("complete")
    need(not any(exit_data[k] for k in ("aborted", "forced", "trailing")) and
         exit_data["rc"] == (-15 if job["api"] == "http" else 0) and
         done["job"] == job and done["pin"] == REGISTRATION, "service completion")
    return folder


def trace(raw, event, assignment):
    phase, _, _, alias, _, arm = assignment[:6]
    markers = [line for line in raw.splitlines() if b"DIAGONAL342" in line]
    mode = POLICY[arm]
    if phase == "timed" or not mode or alias != "T":
        need(not markers and event is None, "spurious marker")
        return
    fields = "arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
    line = f"DIAGONAL342 mode={mode} status=accepted" + "".join(f" {key}={event[key]}" for key in fields)
    need(markers == [line.encode("ascii")] and event["mode"] == mode and event["status"] == "accepted",
         "diagnostic marker")
    n = event["candidates"]
    need(event["arms"] == 2 and ROWS["T"] == event["rows"] <= n <= 33580954 and
         event["scc_bytes"] == n * (28 if arm == "P" else 20) and
         event["scc_bytes"] + 8*n <= LIMITS["memory_mib"] << 20 and
         event["count_seeks"] == event["fill_seeks"] > 0 and
         min(event["edge_seeks"], event["order_seeks"]) > 0, "diagnostic counters")


def call(files, folder, row, expected_row, results, queries):
    phase, unit, block, alias, api, arm, sample, status, count, failure = expected_row
    trace(files[folder + "stderr"], row["event"], expected_row)
    attempt = parse(files[folder + sample + ".attempt"])
    need(attempt["phase"] == sample and queries.setdefault(alias, attempt["query"]) == attempt["query"],
         "request identity")
    frame = parse(files[folder + sample + ".json"])
    record = frame["record"]
    need(frame["end_ns"] - frame["start_ns"] == row["wall_ns"] and record == row["record"] and
         record[api + "_ns"] == row["native_ns"], "native and wall clocks")
    need(row["sample"] == sample and row["status"] == status and record.get("http_status", "-") == failure
         and frame["sha256"] == row["raw_sha256"] and frame["bytes"] == row["size"], "response metadata")
    body = folder + sample + ".srj"
    if status == "match":
        raw = files[body]
        need(digest(raw) == frame["sha256"] and len(raw) == frame["bytes"] and record["status"] == "ok",
             "response integrity")
        value = bag(raw)
        need(len(value[1]) == count and typed(value) == row["typed"] and results.setdefault(alias, value) == value
             and (api == "http" or record["id_rows"] == count), "typed result")
    else:
        need(record["status"] == "memory_limit" and body not in files and
             row["typed"] is None and row["size"] is None and row["raw_sha256"] is None, "memory outcome")
    return "\t".join(map(str, [phase, unit, block, alias, api, arm, sample, status, count, row["size"] or "-",
                               failure, row["native_ns"], row["wall_ns"]])) + "\n"


def phase_receipts(files, phase, evidence):
    folder = phase + "-audit/"
    report = files[folder + "report.json"]
    expected_fields = {k: v for k, v in evidence.items() if k not in ("audit_exit", "report")}
    need(digest(report) == evidence["report"] and phase_fields(parse(report)) == expected_fields and
         files[phase + ".rc"] == b"0\n" and int(files[phase + ".audit.rc"]) == evidence["audit_exit"],
         "phase audit")
    proof = files["work01/" + phase + "/phase.json"]
    samples = files[folder + "samples.jsonl"]
    need(digest(proof) == evidence["receipt"] and digest(samples) == evidence["samples"] and
         digest(files[folder + "resources.jsonl"]) == evidence["resources"], "phase data")
    receipt = parse(proof)
    need(receipt["finished"] is True and len(receipt["jobs"]) == evidence["services"], "service coverage")
    return receipt["jobs"], map(parse, samples.splitlines())


def capture(folder, meta, commands, references=None, requests=None):
    inventory = decode(pinned(folder / "OBSERVATIONS", OBSERVATIONS))
    need(len(inventory) == 3456, "observation inventory")
    files = {k: pinned(folder / k, h) for k, h in inventory.items()}
    qualification(files, meta)
    plan, snapshot = registration(files, meta)
    aliases = dict(zip(dict.fromkeys(job["case"] for job in plan["schedule"]["diagnostic"]), ROWS, strict=True))
    results, queries, lines = dict(references or {}), dict(requests or {}), [CALLS]
    for phase in PHASES:
        receipts, samples = phase_receipts(files, phase, meta["phases"][phase])
        for job, design in zip(plan["schedule"][phase], schedule(phase), strict=True):
            address = (job["phase"], int(job["id"]), job["block"], aliases[job["case"]], job["api"], job["arm"])
            need(design == address, "job assignment")
            base = service(files, plan, snapshot, job, commands[phase, int(job["id"])], receipts[job["id"]])
            for target in expected(design):
                row = next(samples)
                need(all(job[k] == row[k] for k in job), "sample assignment")
                lines.append(call(files, base, row, target, results, queries))
        need(next(samples, None) is None, "extra sample")
    raw = "".join(lines).encode("ascii")
    validate_calls(raw)
    need(len(set(queries.values())) == 4 and commitment(results) == TYPED and digest(raw) == meta["calls"],
         "capture join")
