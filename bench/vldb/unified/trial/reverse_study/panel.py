#!/usr/bin/env python3
"""Two opposite-order local starts with exact ordered proof before timing."""
import argparse
import array
import bisect
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matrix
import resources

SLOTS = [430, 478, 540, 612]
DEFAULT_ARMS = ("A", "D-fixed", "D-paid", "D-lists-wide", "D-lists")
ARMS = (*DEFAULT_ARMS, "D-lists-stride", "D-tier", "D-tier-meet")
LIMIT = (1 << 64) - 1


def require(ok, text):
    if not ok:
        raise ValueError(text)


def boot():
    raw = (subprocess.check_output(["sysctl", "-n", "kern.bootsessionuuid"])
           if sys.platform == "darwin" else Path("/proc/sys/kernel/random/boot_id").read_bytes())
    return hashlib.sha256(raw.strip()).hexdigest()


def recipe(arm):
    if arm == "A":
        return "A", {"TRIPLELIGHT_TRACE_BLOCK_CACHE": "1"}
    options = matrix.options("D-fixed")
    if arm == "D-paid":
        options["TL_SUCCINCT_REVERSE_PIPE"] = "paid"
    return ("D" if arm in ("D-fixed", "D-paid") else arm), options


def archive():
    path = Path(__file__).resolve().parents[4] / "results/unified-scale-01/receipts.json.gz"
    received = json.loads(gzip.decompress(path.read_bytes()))
    packet = json.loads(received["result/packet/queries.json"])
    gold = json.loads(received["result/packet/expected.json"])
    requests = [packet[i] for i in SLOTS]
    _, p, o = requests[0]["scan"]
    require(requests == [{"scan": [None, p, o]}] * 2 + [{"reverse": [o, p]}] * 2, "archived anchors")
    require(all(gold[i]["rows"] == 2_975_397 for i in SLOTS), "archived fanout")
    return p, o


def save(path, obj):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(obj, sort_keys=True, indent=2) + "\n")
    tmp.replace(path)


def packet(ids, p, o):
    """Both spellings share a posting. Scan projects all three columns, reverse only S."""
    require(sys.byteorder == "little" and ids.itemsize == 8, "need little-endian u64")
    queries = []
    expected = []

    def add(label, request, key, values, *, scalar=None):
        queries.append(request)
        expected.append(dict(label=str(label), rows=len(values), sha256=key,
                             scalar=None if scalar is None else str(scalar)))

    def triple(rows):
        h = hashlib.sha256()
        for offset in range(0, len(rows), 65536):
            triples = array.array("Q", (v for s in rows[offset:offset + 65536] for v in (s, p, o)))
            h.update(triples)
        return h.hexdigest()

    scan = triple(ids)
    posting = hashlib.sha256(ids).hexdigest()
    for k in SLOTS[:2]:
        add(k, {"scan": [None, p, o]}, scan, ids)
    for k in SLOTS[2:]:
        add(k, {"reverse": [o, p]}, posting, ids)
    n = len(ids)
    middle = ids[n // 2] if n else 0
    upper = min(middle + 1000, LIMIT)
    for name, mode, prefix in [("pos", 3, [p, o]), ("ops", 5, [o, p])]:
        for label, lo in [("first", 0), ("middle", middle), ("past", LIMIT)]:
            i = bisect.bisect_left(ids, lo)
            answer = ids[i:i + 1]
            add(name + "-" + label, {"seek": [mode, prefix, lo]}, triple(answer), answer)
        for label, lo in [("window", middle), ("empty", upper)]:
            answer = ids[bisect.bisect_left(ids, lo):bisect.bisect_left(ids, upper)]
            add(name + "-" + label, {"range": [mode, prefix, lo, upper]}, triple(answer), answer)
        add(name + "-count", {"count": [mode, prefix]},
            hashlib.sha256(n.to_bytes(16, "little")).hexdigest(), [n], scalar=n)
    return queries, expected


def capture(folder, command, options, seconds, build=False):
    resources_used = resources.run(folder, command, options, seconds, sample=build)
    lines = (folder / "stdout").read_text().splitlines()
    error = (folder / "stderr").read_text(errors="replace")
    if resources_used["status"] == "failed":
        resources_used["status"] = ("oom" if any(word in error.lower() for word in
                                     ("out of memory", "memory allocation of", "cannot allocate memory")) else "error")
    payload = []
    for line in lines:
        try:
            payload.append(json.loads(line))
        except ValueError:
            # A killed worker may leave a torn final line. Preserve the
            # process outcome and all completely flushed answers.
            if resources_used["status"] == "ok":
                resources_used["status"] = "error"
            break
    return dict(resources=resources_used, log=payload, stderr=hashlib.sha256(error.encode()).hexdigest())


def verdicts(record, phase, gold):
    proof = phase == "proof"
    raw = record.get(phase, {})
    header, *rows = raw.get("log") or [None]
    prior = record.get("proof", {}).get("log", [])[1:]
    result = ["blocked"] * (len(gold) * (1 if proof else 2))
    if not raw:
        return result
    status = raw["resources"]["status"]
    if not header or header["proof"] != proof or header["queries"] != len(result):
        result[0] = status if status != "ok" else "error"
        return result
    require(len(rows) <= len(result), "excess response")
    for i, row in enumerate(rows):
        j = i % len(gold)
        # An empty interval can finish within one clock tick. Preserve
        # that zero exactly. Ratio summaries exclude unresolved clocks.
        require(row["slot"] == i and type(row["ns"]) is int and row["ns"] >= 0, "slot")
        ok = (row["rows"], row["scalar"]) == (gold[j]["rows"], gold[j]["scalar"])
        if "fold" in gold[j]:
            ok &= row["fold"] == gold[j]["fold"]
        if proof:
            ok &= row["sha256"] == gold[j]["sha256"]
        else:
            ok &= row["fold"] == prior[j]["fold"]
        result[i] = "completed" if ok else "wrong"
    if len(rows) < len(result):
        result[len(rows)] = status if status != "ok" else "error"
    return result


def execute(args, plan, trial, slot, arm):
    folder = args.out / f"{trial}-{slot}-{arm}"
    folder.mkdir()
    image = folder / "image"
    reader, options = recipe(arm)
    r = dict(boot=boot(), trial=trial, slot=slot, arm=arm, start_ns=time.monotonic_ns())
    require(r["boot"] == plan["boot"], "boot changed")
    r["build"] = capture(folder / "build", [args.binary, reader, "build", args.spo, image],
                         options, args.seconds, build=True)
    path = folder / "result.json"
    save(path, r)
    if r["build"]["resources"]["status"] == "ok":
        r["image"] = resources.identity(image)
        for phase in ("proof", "time"):
            cmd = [args.binary, reader, phase, image, args.out / (phase + ".json")]
            # Cache counters are for the diagnostic proof. Leave the native
            # query timer free of the optional process-wide cache trace.
            flags = options if phase == "proof" else {k: v for k, v in options.items() if not k.startswith("TRIPLELIGHT_TRACE_")}
            r[phase] = capture(folder / phase, cmd, flags, args.seconds)
            save(path, r)
            if r[phase]["resources"]["status"] != "ok" or set(verdicts(r, phase, plan["gold"])) != {"completed"}:
                break
    r["end_ns"] = time.monotonic_ns()
    save(path, r)
    counts = [dict(Counter(verdicts(r, phase, plan["gold"]))) for phase in ("proof", "time")]
    print(trial, slot, arm, r.get("image", {}).get("bytes"), *counts, flush=True)
    if all(set(c) == {"completed"} for c in counts) and r["time"]["resources"]["status"] == "ok":
        image.unlink()
    return r


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--fixture", type=Path, required=True)
    p.add_argument("--spo", type=Path, required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--pair", nargs=2, type=int)
    p.add_argument("--seconds", type=int, default=600)
    p.add_argument("--arms", choices=ARMS, nargs="+", default=DEFAULT_ARMS)
    p.add_argument("--starts", type=int, default=2)
    args = p.parse_args()
    if len(set(args.arms)) != len(args.arms) or min(args.starts, args.seconds) < 1:
        p.error("need distinct arms and positive limits")
    args.out.mkdir()
    pred, obj = args.pair or archive()
    source = resources.identity(args.spo)
    raw = subprocess.check_output([args.fixture, "select", args.spo, str(pred), str(obj)])
    ids = array.array("Q", raw)
    queries, gold = packet(ids, pred, obj)
    save(args.out / "proof.json", queries)
    save(args.out / "time.json", queries * 2)
    plan = dict(version=1, name=args.name, boot=boot(), platform=platform.system(),
                machine=platform.machine(), source=source, trials=args.starts, arms=args.arms,
                options={arm: recipe(arm) for arm in args.arms}, seconds=args.seconds,
                binary=resources.identity(args.binary), fixture=resources.identity(args.fixture),
                queries=queries, gold=gold)
    save(args.out / "plan.json", plan)
    for trial in range(args.starts):
        for slot, arm in enumerate(args.arms[::-1] if trial % 2 else args.arms):
            execute(args, plan, trial, slot, arm)


if __name__ == "__main__":
    main()
