"""Bind the six-server ledger to regenerated inputs, observed response bytes and process records."""
import base64
from collections import Counter
import gzip
import io
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from peers import (BODY_LIMIT, CPU_COUNT, MEMORY_MIB, NATIVE, QLEVER, VIRTUOSO, VIRT_SETTINGS,
                   bag, classify, digest, encoded, fixed, inputs, line, parse, policy, require, revision, sha, slots, uint)
from run_queries import canonical
import peers_store

PRIVATE = re.compile(r"errors/(?:[0-9a-f]{64}\.gz|start-\d+(?:-(?:server|load))?\.log)")
ANSWERS = re.compile(r"answers/([0-9a-f]{64})\.gz")
HARD = {"timeout", "oversized", "transport_error", "cache_error"}
BAGS = {"ok", "mismatch", "count_representation"}


def verify_plan(plan):
    with TemporaryDirectory() as scratch:
        expected = fixed(inputs(Path(scratch)), legacy=plan["format"] == "system-peers-v1")
    extra = {"releases", "driver", "policy", "policy_sha256", "kernel", "arch", "boot_sha256", "cpus", "started_ns"}
    require(plan.keys() == expected.keys() | extra and all(encoded(plan[k]) == encoded(v) for k, v in expected.items()),
            "schedule or input drift")
    policy(encoded(plan["policy"]), plan["policy_sha256"])
    require(sha(plan["boot_sha256"]) and revision(plan["driver"]) and uint(plan["started_ns"], 1)
            and all(re.fullmatch("[A-Za-z0-9._+-]{1,100}", plan[k]) for k in ("arch", "kernel")), "host or driver")
    cpus = plan["cpus"]
    require(len(cpus) == CPU_COUNT and cpus == sorted(set(cpus)) and all(uint(v) for v in cpus), "CPU set")
    require(plan["releases"].keys() == {"base", "candidate"}, "missing release")
    for key, v in plan["releases"].items():
        require(v.keys() == {"label", "revision", "archive_sha256", "binary_sha256"}
                and v["label"] in ({"fresh1", "sysref1"} if key == "base" else {"sys1"})
                and revision(v["revision"]) and sha(v["archive_sha256"]) and sha(v["binary_sha256"]), "build pin")


def accounting(record):
    optional = {"pgmajfault", "read_bytes"}
    required = {"current_bytes", "peak_bytes", "anon_bytes", "file_bytes", "max_events", "oom", "oom_kill"}
    peak = 0
    for name in ("ready", "warmed", "end", "final"):
        if name not in record:
            continue
        snapshot = record[name]
        keys = required | optional | (set() if name == "final" else {"cpu_usec"})
        require(snapshot.keys() == keys and all(uint(x) or (x is None and k in optional)
                                               for k, x in snapshot.items()), "worker accounting")
        require(snapshot["peak_bytes"] >= peak, "cgroup lifetime peak decreased")
        peak = snapshot["peak_bytes"]
    if "controls" in record:
        controls = {"memory.max": MEMORY_MIB << 20, "memory.swap.max": 0}
        if record["arm"] not in {"qlever", "virtuoso"}:
            controls["memory.oom.group"] = 1
        require(encoded(record["controls"]) == encoded(controls), "different memory budget")
    if "warmed" in record and "end" in record:
        require(record["end"]["cpu_usec"] >= record["warmed"]["cpu_usec"], "decreasing CPU counter")
    if record.get("store") is not None:
        require(record["store"].keys() == {"files", "logical", "physical"}
                and all(uint(v) for v in record["store"].values()), "invalid disk record")


def build(arm, info, completed):
    pins = {
        "oxigraph": dict(binary_sha256=NATIVE["oxigraph"], version="oxigraph 0.5.14"),
        "fuseki": dict(jena_core_sha256=NATIVE["apache-jena-6.4.0/lib/jena-core-6.4.0.jar"],
                       fuseki_sha256=NATIVE["apache-jena-fuseki-6.4.0/fuseki-server.jar"], version="6.4.0"),
        "qlever": dict(image=QLEVER),
        "virtuoso": dict(image=VIRTUOSO, settings=VIRT_SETTINGS),
    }.get(arm, {})
    extra = {"load_s"}
    if arm in {"oxigraph", "fuseki"}:
        extra.add("optimization_s")
    if not pins:
        extra.add("files")
        if "files" in info:
            files = info["files"]
            require(files.keys() == peers_store.FILES, "store files")
            for row in files.values():
                require(row.keys() == {"magic", "sha256", "bytes"} and uint(row["bytes"], 8) and sha(row["sha256"])
                        and re.fullmatch("RDF[A-Z0-9]{5}", row["magic"]), "store identity")
    else:
        extra.add("store_mb")
    if "grant_warning" in info:
        require(arm == "virtuoso" and info["grant_warning"] == "GRANT failed", "unexpected grant warning")
        extra.add("grant_warning")
    require(info.keys() <= pins.keys() | extra and all(info[k] == pins[k] for k in pins.keys() & info.keys()),
            "peer identity")
    if completed:
        require(info.keys() == pins.keys() | extra, "incomplete loader observations")
    for k in info.keys() & {"store_mb", "load_s", "optimization_s"}:
        v = info[k]
        require((k == "store_mb" and v is None)
                or (type(v) in (float, int) and math.isfinite(v) and v >= 0), "loader metrics")


def start(record, index, family, arm):
    required = {"index", "arm", "family", "started_ns", "ended_ns", "build", "outcomes", "free_bytes"}
    observed = {"controls", "ready", "warmed", "end", "store", "window_ns"}
    if arm not in {"qlever", "virtuoso"}:
        observed.add("final")
    require(required <= record.keys() <= required | observed | {"cause", "error"}
            and uint(record["index"]) and (record["index"], record["family"], record["arm"]) == (index, family, arm)
            and uint(record["free_bytes"]), "launch identity")
    if "window_ns" in record:
        require(uint(record["window_ns"], 1), "invalid timed window")
    if "cause" not in record:
        require(observed <= record.keys(), "missing snapshots")
    else:
        require(record["cause"] in HARD | {"time_guard", "disk_guard", "engine_error"}, "unsupported stop")
    require(("error" in record) == (record.get("cause") == "engine_error"), "engine failure evidence")
    if "error" in record:
        require(re.fullmatch("[A-Za-z_]{1,60}", record["error"]), "exception label")
    build(arm, record["build"], "cause" not in record)
    accounting(record)


def decompress(payload):
    with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
        body = stream.read(BODY_LIMIT + 1)
    require(len(body) <= BODY_LIMIT, "answer exceeds registered limit")
    return body


def response(row, spec, profile, raw, memo):
    """Reparse bytes and recompute the typed commitment two ways, outside all timers."""
    wire = row["wire_sha256"]
    require(sha(wire) and wire in raw and row["code"] == 200 and uint(row["bytes"], 1), "missing response")
    key = wire, profile
    if key not in memo:
        data = decompress(raw[wire])
        require(digest(data) == wire and len(data) <= BODY_LIMIT, "response digest or size")
        payload = bag(data, qlever=profile == "qlever", virtuoso=profile == "virtuoso")
        require(canonical(data, False) == [payload.count(b"\n"), digest(payload)], "independent canonicalizer")
        memo[key] = len(data), payload
    size, payload = memo[key]
    require(row["bytes"] == size, "wrong byte count")
    return classify(spec, payload)


def sample(row, i, iteration, spec, arm, raw, memo, *, legacy=False):
    fixed_keys = {"iteration", "id", "index", "status"}
    require(encoded([row["index"], row["iteration"], row["id"]]) == encoded([i, iteration, spec["id"]]),
            "wrong query slot")
    status = row["status"]
    if status in {"unattempted", "cache_error"}:
        require(row.keys() == (fixed_keys | ({"cause"} if status == "unattempted" else set()))
                and (status != "cache_error" or arm == "qlever"), "unattempted or cache status")
        return
    keys = fixed_keys | {"cache", "ns"}
    cache = row["cache"]
    if arm == "qlever":
        require(isinstance(cache, dict) and "num-results-unpinned" in cache
                and all(re.fullmatch("[a-z-]+", k) and type(v) is int and v == 0 for k, v in cache.items()),
                "cache invalidation")
    else:
        require(cache is None, "unexpected cache state")
    require(uint(row["ns"], 1), "invalid latency")
    if "code" in row:
        require(uint(row["code"], 100) and row["code"] < 600, "HTTP code")
        keys.add("code")
    if status in BAGS:
        profile = "standard" if legacy and arm == "virtuoso" else arm
        result = response(row, spec, profile, raw, memo)
        require(all(row[k] == v for k, v in result.items()) and uint(row["typed"][0]), "response classification")
        keys.update({"bytes", "wire_sha256", *result})
    elif status in {"invalid_answer", "wrong_mime", "http_error"}:
        require(sha(row["wire_sha256"]) and uint(row["bytes"]) and row["bytes"] <= BODY_LIMIT
                and (row["code"] != 200) == (status == "http_error"), "response rejection")
        keys.update({"bytes", "wire_sha256"})
    else:
        require(status in HARD, "unexpected outcome")
    require(row.keys() == keys, "unknown sample fields")


def verify(data, *, from_raw=False):
    keys = {"plan", "starts", "samples", "complete", "answers", "stores"}
    require(data.keys() == (keys if from_raw else keys | {"layouts"}), "archive fields")
    plan, starts, rows, final = (data[k] for k in ("plan", "starts", "samples", "complete"))
    verify_plan(plan)
    hashes = {"plan.json": digest(encoded(plan))}
    for k in ("starts", "samples"):
        hashes[k + ".jsonl"] = digest(b"".join(map(line, data[k])))
    raw = {}
    for key, value in data["answers"].items():
        require(sha(key), "wire name")
        raw[key] = base64.b64decode(value, validate=True)
        hashes["answers/" + key + ".gz"] = digest(raw[key])
    stores = {}
    for key, value in data["stores"].items():
        stores[key] = base64.b64decode(value, validate=True)
        require(digest(stores[key]) == key, "invalid snapshot hash")
        hashes["stores/" + key] = key
    require(final.keys() == {"files", "free_bytes", "ended_ns"} and uint(final["free_bytes"]), "completion fields")
    for name, value in final["files"].items():
        if PRIVATE.fullmatch(name):
            require(sha(value), "private file commitment")
            hashes[name] = value
    require(final["files"] == hashes, "raw file commitments")
    require(len(starts) == len(plan["schedule"]), "missing starts")
    faults = {f"errors/{row['wire_sha256']}.gz" for row in rows
              if row["status"] in {"invalid_answer", "wrong_mime", "http_error"}}
    require(faults == {name for name in hashes if name.startswith("errors/") and name.endswith(".gz")},
            "missing rejected response or orphaned payload")
    position, end, memo = 0, plan["started_ns"], {}
    for i, (record, (family, arm)) in enumerate(zip(starts, plan["schedule"])):
        start(record, i, family, arm)
        require(uint(record["started_ns"], end) and uint(record["ended_ns"], record["started_ns"]), "start interval")
        end = record["ended_ns"]
        counts = Counter()
        stopped = False
        abort = None
        elapsed = 0
        for iteration, spec in slots(plan, i):
            row = rows[position]
            position += 1
            sample(row, i, iteration, spec, arm, raw, memo, legacy=plan["format"] == "system-peers-v1")
            if iteration > 0:
                elapsed += row.get("ns", 0)
            require(not stopped or row["status"] == "unattempted", "continued after abort")
            if row["status"] == "unattempted":
                require(record["cause"] == row["cause"], "unbound omission")
            if row["status"] in HARD:
                abort = row["status"]
            stopped = row["status"] in HARD | {"unattempted"}
            counts[row["status"]] += 1
        cause = record.get("cause")
        if "window_ns" in record:
            require(record["window_ns"] >= elapsed, "timings exceed enclosing window")
        if cause == "engine_error":
            require(f"errors/start-{i}.log" in hashes, "missing launch failure")
        elif cause in {"disk_guard", "time_guard"}:
            require(counts.keys() == {"unattempted"} and not record["build"], "inconsistent guard")
        else:
            require(cause == abort, "unbound abort")
        require(encoded(counts) == encoded(record["outcomes"]), "wrong status totals")
    require(position == len(rows) and uint(final["ended_ns"], end), "run completion or slot count")
    require(raw.keys() == {wire for wire, _ in memo}, "unreferenced answer payloads")
    layouts = peers_store.replay(starts, stores, plan["graphs"])
    if from_raw:
        data["layouts"] = layouts
    else:
        require(encoded(data["layouts"]) == encoded(layouts), "snapshot diagnostics differ")
    return data


def load(path):
    if not path.is_dir():
        return verify(parse(gzip.decompress(path.read_bytes())))
    final = parse((path / "complete.json").read_bytes())
    paths = {str(p.relative_to(path)): p for p in path.rglob("*") if p.is_file()}
    require(paths.keys() == final["files"].keys() | {"complete.json"}, "missing or extra raw files")
    answers, rejected, stores = {}, {}, {}
    for name, checksum in final["files"].items():
        raw = paths[name].read_bytes()
        require(digest(raw) == checksum, "changed raw file")
        if match := ANSWERS.fullmatch(name):
            answers[match[1]] = base64.b64encode(raw).decode("ascii")
        elif name.startswith("stores/"):
            require(name == "stores/" + checksum, "snapshot name changed")
            stores[checksum] = base64.b64encode(raw).decode("ascii")
        elif name.startswith("errors/") and name.endswith(".gz"):
            payload = decompress(raw)
            wire = digest(payload)
            require(name == f"errors/{wire}.gz", "rejected response hash")
            rejected[wire] = len(payload)
    journal = {k: [parse(x) for x in paths[k + ".jsonl"].read_bytes().splitlines()] for k in ("starts", "samples")}
    for row in journal["samples"]:
        if row["status"] in {"invalid_answer", "wrong_mime", "http_error"}:
            require(rejected[row["wire_sha256"]] == row["bytes"], "rejected body size")
    return verify(dict(plan=parse(paths["plan.json"].read_bytes()), complete=final,
                       answers=answers, stores=stores, **journal), from_raw=True)
