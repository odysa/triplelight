"""Mirrored, single-worker diagnostics. Inputs are generated or explicitly registered training dumps."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ARMS = ["one", "cyclic", "six", "sparse", "auto", "tiled", "trained", "copy"]
PAIRS = ["adjacent", "matched", "trained_pairs", "complete"]
COVERS = ["cover", "trained_cover", "dual"]
BANDS = ["bands", "balanced", "band4", "band7"]
ANCHORS = ["anchors", "anchor4", "anchor7"]
PRUNED = ["catalog", "pruned", "catalog7", "pruned7"]
WINDOWS = ["window4", "window64"]
ROUTES = ["route4", "route64", "trained_route4", "trained_route64"]
FACTORS = ["sum_six", "sum_dual", "sum_pair", "sum_stream", "sum_fold",
           "sum_10_pair", "sum_10_stream", "sum_10_fold",
           "sum_reverse", "sum_cross", "sum_10_reverse", "sum_10_cross"]
WEIGHTS = ["weight_six", "weight_dual", "weight_reverse", "weight_cross", "weight_delay", "weight_lazy"]
OPS = ["spo", "sop", "pso", "pos", "osp", "ops", "contains", "seek", "fwd", "rev",
       "predicates", "pattern", "count", "intersect", "intersect_count", "join", "aggregate"]
EXTRA = ["adjacent_count", "adjacent_merge"]
GENERATED = ["dense", "hubs", "random", "repeated"]


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def boot():
    if platform.system() == "Darwin":
        signature = subprocess.check_output(["sysctl", "-n", "kern.boottime"])
    else:
        signature = Path("/proc/sys/kernel/random/boot_id").read_bytes()
    return hashlib.sha256(signature).hexdigest()


def training(dump):
    meta = json.loads((dump / "native.json").read_text())
    path = dump / "rows.bin"
    require(meta["order"] == "SPO" and meta["layout"] == "A" and
            meta["encoding"] == "u64le[3]" and meta["dump_sha256"] == checksum(path)
            and meta["rows"] * 24 == path.stat().st_size, "training context")
    return path, meta


def plan(config):
    for dataset in config["data"]:
        for i in range(config["pairs"]):
            for rev in [False, True]:
                for arm in config["arms"][::-1 if rev else 1]:
                    yield dict(dataset=dataset, pair=i, reverse=rev, arm=arm)


def operation_names(config):
    if config["format"] in ("tl-adaptive-weight-1", "tl-adaptive-weight-2"):
        return ["weight", "degree"]
    if config["format"] == "tl-adaptive-factor-1":
        return ["sum"]
    if config["format"] == "tl-adaptive-training-1":
        return OPS
    require(config["format"] == "tl-adaptive-training-2", "format")
    return OPS + EXTRA


def check(config, row, references):
    data, arm = row["dataset"], row["arm"]
    require(row.get("status") == 0 and not row.get("timeout") and not row.get("error"), "child failed")
    head, *ops = row["events"]
    require(head["bytes"] == sum(head[k] for k in ("payload", "navigation", "replicas", "framing")),
            "byte accounting")
    require(bool(head["metered"]) and head["rows"] == config["data"][data]["rows"], "rows")
    if arm not in ["cyclic", "six", "copy", "complete", "sum_six", "sum_dual", "weight_dual", "weight_six", *COVERS]:
        require(head["replicas"] == 0, "unexpected copied masks")
    require([op["op"] for op in ops] == operation_names(config), "incomplete operations")
    if len(ops) > len(OPS):
        require(ops[-2]["hash"] == ops[-1]["hash"], "direct and materialized counts differ")
    for op in ops:
        name = op["op"]
        n = 1 if name in OPS[:6] else config["queries"]
        if name in ("join", "aggregate"):
            n = min(4, n)
        require(len(op["ns"]) == n and all(v >= 0 for v in op["ns"]), "timer samples")
        if name in OPS[:6]:
            require(op["results"] == head["rows"] and op["decoded"] >= head["rows"], "scan")
        if name in ("sum", "weight", "degree"):
            require(op["results"] == n and 0 <= op["multi_buffered"] <= n, "aggregate cardinality")
            if arm.endswith(("_fold", "_cross", "_lazy")):
                require(op["decoded"] == op["sorted"] == 0, "compressed fold materialized triples")
            if arm.endswith("_stream"):
                require(op["buffered"] == 0, "streamed aggregate retained candidates")
        if head["engine"] == "adaptive" and name in ("count", "intersect", "intersect_count", "adjacent_count"):
            require(op["decoded"] == op["buffered"] == op["sorted"] == 0, "materialization")
    signature = [(op["op"], op["results"], op["hash"]) for op in ops]
    require(references.setdefault(data, signature) == signature, "different query digest")
    require(row["rss"] > 0 and row["user_s"] >= 0, "missing process metrics")


def attempt(binary, source, arm, q, deadline, extra=(), guard=None):
    with tempfile.TemporaryFile() as log:
        start = time.monotonic()
        with subprocess.Popen([binary, source, arm, str(q), *extra], stdout=log, stderr=log) as child:
            timeout = False
            try:
                while True:
                    if guard:
                        guard()
                    got, status, usage = os.wait4(child.pid, os.WNOHANG)
                    if got:
                        break
                    if time.monotonic() - start > deadline:
                        timeout = True
                        child.kill()
                        _, status, usage = os.wait4(child.pid, 0)
                        break
                    time.sleep(0.025)
            except BaseException:
                child.kill()
                raise
            child.returncode = os.waitstatus_to_exitcode(status)
        log.seek(0)
        raw = log.read().decode(errors="replace")
    try:
        events = list(map(json.loads, raw.splitlines()))
    except ValueError:
        events = [dict(unparsed=raw)]
    return dict(status=child.returncode, timeout=timeout, user_s=usage.ru_utime,
                sys_s=usage.ru_stime, io_in=usage.ru_inblock, io_out=usage.ru_oublock,
                rss=usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024), events=events)


def run(args):
    binary = args.binary.resolve(strict=True)
    require(len(set(args.arms)) == len(args.arms) and args.queries > 0 and args.pairs > 0,
            "invalid settings")
    sources, data = {}, {}
    for case in args.cases:
        if case in GENERATED:
            sources[case] = case
            data[case] = dict(rows=992000 if case == "hubs" else 1000000)
        else:
            sources[case], data[case] = training(args.input / ("l4-pilot-" + case))
    require(len(data) == len(args.cases), "duplicate datasets")
    code = [*HERE.rglob("*.rs"), Path(__file__), HERE.parent / "contract.rs",
            HERE.parent / "permutations.rs", HERE.parent / "operations.rs"]
    modes = {"tl-adaptive-factor-1" if arm in FACTORS else
             "tl-adaptive-weight-2" if arm in WEIGHTS else
             "tl-adaptive-training-2" for arm in args.arms}
    require(len(modes) == 1, "cannot mix different operation sets")
    format_name, = modes
    config = dict(format=format_name, data=data, arms=args.arms, pairs=args.pairs,
                  queries=args.queries, deadline=args.deadline, kernel=platform.release(),
                  os=platform.system(), machine=platform.machine(), boot=boot(), binary=checksum(binary),
                  revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=HERE).strip(),
                  compiler=subprocess.check_output(["rustc", "+1.100.0", "-vV"], text=True).splitlines(),
                  code={str(p.relative_to(HERE.parent)): checksum(p) for p in sorted(code)})
    references = {}
    count = failures = 0
    with args.ledger.open("x") as out:
        def append(item):
            print(json.dumps(item, separators=(",", ":")), file=out, flush=True)
        append(config)
        for row in plan(config):
            count += 1
            try:
                row.update(attempt(binary, sources[row["dataset"]], row["arm"], args.queries, args.deadline))
                check(config, row, references)
            except Exception as error:
                row["error"] = f"{type(error).__name__}: {error}"
                failures += 1
            finally:
                append(row)
        append(dict(count=count, failures=failures, binary=checksum(binary), boot=boot()))
    print(f"{count} starts, {failures} failures")
    replay(args.ledger)


def replay(path):
    config, *rows, final = map(json.loads, path.read_text().splitlines())
    require(final["count"] == len(rows)
            and not final["failures"] and config["boot"] == final["boot"]
            and config["binary"] == final["binary"], "incomplete ledger")
    groups, references = defaultdict(list), {}
    for row, expected in zip(rows, plan(config), strict=True):
        require(all(row[k] == v for k, v in expected.items()), "schedule")
        check(config, row, references)
        groups[row["dataset"], row["arm"]].append(row)
    reports = []
    for (data, arm), attempts in groups.items():
        base = config["data"][data]
        heads = [r["events"][0] for r in attempts]
        fields = ("bytes", "payload", "navigation", "replicas", "framing")
        size = {k: heads[0][k] for k in fields}
        require(all(all(h[k] == v for k, v in size.items()) for h in heads), "bytes changed")
        med = {k: statistics.median(h[k] for h in heads) for k in ("build_ns", "write_ns", "open_ns")}
        med["process_rss"] = statistics.median(r["rss"] for r in attempts)
        med["process_cpu_s"] = statistics.median(r["user_s"] + r["sys_s"] for r in attempts)
        operations = {}
        for i, name in enumerate(operation_names(config)):
            measured = [r["events"][i+1] for r in attempts]
            ns = sorted(t for r in measured for t in r["ns"])
            logical = {k: measured[0][k] for k in ("results", "bytes", "decoded", "buffered", "sorted")}
            if name in ("sum", "weight", "degree"):
                logical["multi_buffered"] = measured[0]["multi_buffered"]
            if config["format"] == "tl-adaptive-weight-2":
                logical["weight_calls"] = measured[0]["weight_calls"]
            require(all(all(m[k] == v for k, v in logical.items()) for m in measured), "work changed")
            operations[name] = dict(**logical, n=len(ns), p50_ns=statistics.median(ns),
                                    p95_ns=ns[(len(ns)*95-1)//100], p99_ns=ns[(len(ns)*99-1)//100])
        report = dict(data=data, arm=arm, n=len(attempts), rows=base["rows"], **size, **med,
                      index_bpt=size["bytes"]/base["rows"], operations=operations)
        if "dictionary_bytes" in base:
            report["with_dictionary_bpt"] = (size["bytes"]+base["dictionary_bytes"])/base["rows"]
            report["reference_native_bpt"] = base["native_bytes"]/base["rows"]
        reports.append(report)
    return reports


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger", type=Path)
    p.add_argument("--replay", action="store_true")
    p.add_argument("--binary", type=Path)
    p.add_argument("--input", type=Path)
    p.add_argument("--pairs", type=int, default=1)
    p.add_argument("--queries", type=int, default=96)
    p.add_argument("--deadline", type=float, default=180)
    p.add_argument("--arms", nargs="+", choices=ARMS+PAIRS+COVERS+BANDS+ANCHORS+PRUNED+WINDOWS+ROUTES+FACTORS+WEIGHTS+["margins"], default=ARMS)
    p.add_argument("--cases", nargs="+", choices=[*GENERATED, "ontology", "citations"],
                   default=["ontology", "citations"])
    args = p.parse_args()
    if args.replay:
        print(json.dumps(replay(args.ledger), indent=2))
    else:
        run(args)


if __name__ == "__main__":
    main()
