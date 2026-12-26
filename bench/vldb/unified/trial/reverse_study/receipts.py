#!/usr/bin/env python3
"""Pack and replay the reverse posting panel without the input or built images.

    python3 receipts.py pack receipts.json.gz run1 run2 --pilot pilot1
    python3 receipts.py audit receipts.json.gz --tables new-directory

One-start runs are always pilots. Use --interrupted to preserve an unfinished
pilot with its remaining starts blocked. Measurements require opposite orders,
one boot, matching executables and non-overlapping starts. A valid receipt can
contain failed processes and wrong answers. Check the reported denominators.
"""

import argparse
import array
from functools import cache
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import re

import panel
from panel import require
import scale_capture
from flow_checks import integer, unique

import comparisons

SCHEMA = "reverse-receipts-v1"
PHASES = ("build", "proof", "time")
SECTIONS = ("payload", "navigation", "replicas", "framing")
SHA = re.compile("[0-9a-f]{64}")


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def decode(data):
    return json.loads(data, object_pairs_hook=unique)


def signature(item):
    require(
        set(item) == {"bytes", "sha256"}
        and integer(item["bytes"])
        and item["bytes"] > 0
        and SHA.fullmatch(item["sha256"]),
        "file identity",
    )


@cache
def archive_files():
    path = Path(__file__).resolve().parents[4] / "results/unified-scale-01/receipts.json.gz"
    payload = gzip.decompress(path.read_bytes())
    require(sha256(payload).hexdigest() == scale_capture.PUBLIC, "changed 100M archive")
    return decode(payload)


@cache
def archived():
    files = archive_files()
    source = decode(files["result/host.json"])["dump"]
    queries = decode(files["result/packet/queries.json"])
    gold = decode(files["result/packet/expected.json"])
    return source, [queries[i] for i in panel.SLOTS], [gold[i] for i in panel.SLOTS]


def fold(values):
    """Mirror query.rs on known words. A scalar contributes two little-endian words."""
    result = 0
    for value in values:
        result = (((result << 7) | (result >> 57)) + value) & panel.LIMIT
    return result


def packet(plan):
    """Reconstruct query parameters, duplicated answers and known digests."""
    questions, gold = plan["queries"], plan["gold"]
    require(len(questions) == len(gold) == 16, "packet length")
    _, p, o = questions[0]["scan"]
    middle = questions[5]["seek"][2]
    n = gold[0]["rows"]
    require(all(integer(i) and i <= panel.LIMIT for i in (n, p, o, middle)), "packet IDs")
    require(n <= plan["source"]["bytes"] // 24, "posting longer than input")
    # Only the median ID determines the bounds. The fixture oracle supplies
    # the full-stream digests, which cannot be derived from the median.
    ids = array.array("Q", [middle] if n else [])
    expected, sample = panel.packet(ids, p, o)
    require(encode(questions) == encode(expected), "query parameters")
    for i, (answer, ref) in enumerate(zip(gold, sample, strict=True)):
        rows = answer["rows"]
        require(
            answer.keys() == ref.keys()
            and answer["label"] == ref["label"]
            and integer(rows)
            and SHA.fullmatch(answer["sha256"]),
            "answer metadata",
        )
        if "count" in questions[i]:
            digest = sha256(n.to_bytes(16, "little")).hexdigest()
            require(rows == 1 and answer["scalar"] == str(n) and answer["sha256"] == digest, "count")
        else:
            require(answer["scalar"] is None and rows <= n, "non-scalar")
            require((answer["sha256"] == sha256(b"").hexdigest()) == (rows == 0), "empty answer")
    for i, j in [(0, 1), (2, 3), *((k, k + 6) for k in range(4, 10))]:
        require(gold[i] == dict(gold[j], label=gold[i]["label"]), "duplicate answer")
    require(
        gold[2]["rows"] == n
        and gold[4]["rows"] == int(n > 0)
        and gold[5] == sample[5]
        and gold[6]["rows"] <= 1
        and bool(gold[7]["rows"]) == bool(n and middle < panel.LIMIT)
        and gold[7]["rows"] <= min(1000, n - n // 2)
        and gold[8]["rows"] == 0,
        "seek or range",
    )
    if n <= 1:
        require(gold == sample, "singleton or empty posting")

    # A timing fold is checked against this start's exact proof. Equal byte
    # streams must also agree across positions, readers and fresh starts.
    folds = {sha256(b"").hexdigest(): 0, gold[9]["sha256"]: fold([n, 0])}
    if n:
        folds[gold[5]["sha256"]] = fold([middle, p, o])
    if gold[6]["rows"]:
        last = [panel.LIMIT, p, o]
        require(gold[6]["sha256"] == sha256(array.array("Q", last)).hexdigest(), "past-end seek")
        folds[gold[6]["sha256"]] = fold(last)
    source, anchors, answers = archived()
    matched = plan["source"] == source and questions[:4] == anchors
    if matched:
        for item, ref in zip(gold[:4], answers, strict=True):
            require(all(item[k] == ref[k] for k in ("rows", "scalar", "sha256")), "100M answer")
            folds[item["sha256"]] = ref["fold"]
    return folds, matched


def schedule(plan):
    arms = plan["arms"]
    require(arms and len(arms) == len(set(arms)) and set(arms) <= set(panel.ARMS), "arms")
    require(integer(plan["trials"]) and plan["trials"] >= 1, "start count")
    for trial in range(plan["trials"]):
        for slot, arm in enumerate(arms[::-1] if trial % 2 else arms):
            yield trial, slot, arm


def check_plan(plan, pilot):
    require(type(pilot) is bool and type(plan["version"]) is int and plan["version"] == 1, "version")
    require(
        all(isinstance(plan[k], str) and plan[k].strip() for k in ("name", "platform", "machine"))
        and SHA.fullmatch(plan["boot"]),
        "host or name",
    )
    for key in ("source", "binary", "fixture"):
        signature(plan[key])
    require(plan["source"]["bytes"] % 24 == 0 and integer(plan["seconds"]) and plan["seconds"] > 0, "limits")
    require(plan["options"] == {arm: list(panel.recipe(arm)) for arm in plan["arms"]}, "recipe")
    if not pilot:
        require(plan["trials"] in (2, 4) and {"A", "D-fixed"} <= set(plan["arms"]), "uncrossed measurement")
    return packet(plan)


def process(raw, phase):
    use = raw["resources"]
    status = use["status"]
    require(
        status in ("ok", "error", "oom", "timeout")
        and type(use["exit_code"]) is int
        and (status != "ok" or use["exit_code"] == 0)
        and (status != "oom" or use["exit_code"] != 0),
        "exit status",
    )
    require(SHA.fullmatch(raw["stderr"]) and isinstance(raw["log"], list), "capture")
    require(
        all(
            integer(use[k])
            for k in ("wall_ns", "max_rss_bytes", "minor_faults", "major_faults", "in_blocks", "out_blocks")
        )
        and use["wall_ns"] > 0,
        "process costs",
    )
    require(
        all(
            type(use[k]) in (int, float) and math.isfinite(use[k]) and use[k] >= 0
            for k in ("system_s", "user_s")
        ),
        "CPU time",
    )
    peak, samples = use["temporary_peak_sampled_bytes"], use["temporary_samples"]
    if phase == "build":
        require(integer(peak) and integer(samples) and samples >= 1, "scratch samples")
    else:
        require(peak is None and samples is None, "unmeasured scratch")
    return status


def build(start, plan, engine):
    log = start["build"]["log"]
    require(len(log) == 1, "build header")
    item = log[0]
    signature(start["image"])
    require(
        item["format"] == "unified-build-v1"
        and item["engine"] == engine
        and all(integer(item[k]) for k in ("input_rows", "load_ns", "build_ns", "persist_ns"))
        and item["input_rows"] * 24 == plan["source"]["bytes"],
        "build parameters",
    )
    require(
        item["load_ns"] + item["build_ns"] + item["persist_ns"] <= start["build"]["resources"]["wall_ns"],
        "build duration",
    )
    size = item["size"]
    require(
        set(size) == {*SECTIONS, "total"}
        and all(integer(n) for n in size.values())
        and sum(size[k] for k in SECTIONS) == start["image"]["bytes"] == size["total"],
        "image accounting",
    )
    return size


def posting(query):
    """A two-field POS/OPS prefix, in canonical (predicate, object) order."""
    match query:
        case {"scan": [None, int(p), int(o)]} | {"reverse": [int(o), int(p)]}:
            return p, o
        case {"range": args} | {"seek": args} | {"count": args}:
            order, prefix, *_ = args
            if order in (3, 5) and len(prefix) == 2:
                return tuple(prefix if order == 3 else prefix[::-1])
    return None


def listing(extra, size, plan, engine):
    """Check necessary admission conditions even for unqueried postings."""
    lists = extra["lists"]
    cells = 65_536 if engine in ("D-tier", "D-tier-meet") else 128
    require(len(lists) <= cells, "admission count")
    keys = []
    for item in lists:
        key = item["po"]
        require(
            len(key) == 2
            and all(integer(v) and v <= panel.LIMIT for v in key)
            and all(
                integer(item[k]) and 0 < item[k] <= panel.LIMIT
                for k in ("bytes", "subjects", "probe_rows", "probe_read_bytes")
            ),
            "posting metadata",
        )
        keys.append(tuple(key))
    require(keys == sorted(set(keys)) and sum(v["bytes"] for v in lists) == size["replicas"], "posting bytes")
    # The archived projection is distinct. Other SPO inputs may contain
    # duplicates. Disjoint PO groups supply a lower bound on distinct rows.
    raw = plan["source"]["bytes"] // 24
    covered = sum(item["subjects"] for item in lists)
    require(covered <= raw, "posting size")
    rows = raw if plan["source"] == archived()[0] else covered
    minimum = max(256, (rows + cells - 1) // cells)
    for item in lists:
        n, cost, price = item["subjects"], item["probe_read_bytes"], item["bytes"]
        blocks = (n + 255) // 256
        overhead = 40 + 24 * blocks
        # Endpoints come from fences. A singleton tail has just one.
        inside = n - 2 * blocks + int(n % 256 == 1)
        tags = n // 256 + int(n % 256 > 2) if engine == "D-lists-stride" else 0
        require(
            n >= minimum
            and item["probe_rows"] == 64
            and cost >= 8192
            and overhead <= price <= overhead + 8 * inside + tags
            and (engine != "D-lists-wide" or price == overhead + 8 * inside)
            and price < min(panel.LIMIT, cost * n) // 64,
            "posting admission",
        )
    return dict(zip(keys, lists, strict=True))


def coarse_work(extra, keys, target):
    meter = extra["reverse"]
    fields = ("block_headers", "opened_blocks", "lookups", "hits", "fence_probes", "comparisons")
    require(
        all(integer(meter[k]) for k in fields)
        and meter["hits"] <= meter["lookups"]
        and meter["opened_blocks"] <= meter["block_headers"]
        and (not meter["hits"] or target in keys),
        "reverse work",
    )


def tier_work(engine, row, keys, plan, i):
    """Replay directory lookups, including a miss on either side of a join."""
    q = plan["queries"][i]
    meter = row["extra"]["reverse"]
    target = posting(q)
    lookups = [target] if target else []
    degree_bytes = 8 if target in keys else 0
    if "range" in q:
        _, _, lo, hi = q["range"]
        if hi is not None and lo >= hi:
            degree_bytes = 0  # Empty intervals return before reading the degree.
    if engine == "D-tier-meet" and q.keys() & {"intersect", "intersect_count"}:
        pair = next(iter(q.values()))
        if all(order in (3, 5) for order, _, _ in pair):
            left, right = [(a, b) if order == 3 else (b, a) for order, a, b in pair]
            lookups = [left, right] if left in keys else [left]
            if left in keys and right in keys:
                degree_bytes = 8 if left == right and "intersect_count" in q else 16
    if not keys:
        lookups = []
    fields = ("block_headers", "opened_blocks", "lookups", "hits", "fence_probes", "comparisons")
    require(
        all(integer(meter[k]) for k in fields)
        and integer(meter.get("residual_probes", 0))
        and meter["lookups"] == len(lookups)
        and meter["hits"] == sum(key in keys for key in lookups)
        and meter["opened_blocks"] <= meter["block_headers"]
        and meter["comparisons"] >= len(lookups)
        and row["read_bytes"] >= (
            degree_bytes + 16 * meter["comparisons"] + 8 * meter["fence_probes"]
            + 24 * meter["block_headers"] + meter.get("residual_probes", 0)
        ),
        "tiered work",
    )


def answers(start, plan, engine, phase, size, folds):
    raw = start[phase]
    proof = phase == "proof"
    count = len(plan["gold"]) * (1 if proof else 2)
    log = raw["log"]
    require(
        len(log) <= count + 1 and (len(log) == count + 1 or raw["resources"]["status"] != "ok"),
        "query stream length",
    )
    if log:
        header = log[0]
        require(
            header["format"] == "unified-query-v1"
            and header["engine"] == engine
            and header["native"] is False
            and header["proof"] is proof
            and integer(header["queries"])
            and header["queries"] == count
            and integer(header["open_ns"])
            and encode(header["size"]) == encode(size),
            "query header",
        )
    verdicts = panel.verdicts(start, phase, plan["gold"])
    tiered = engine in ("D-tier", "D-tier-meet")
    for i, row in enumerate(log[1:]):
        require(
            all(integer(row[k]) for k in ("slot", "ns", "rows", "fold", "decoded", "buffered", "sorted"))
            and row["slot"] == i
            and row["fold"] <= panel.LIMIT,
            "query counters",
        )
        require(
            row["metered"] is (engine not in ("A-production", "B-independent", "C-shared"))
            and (integer(row["read_bytes"]) if row["metered"] else row["read_bytes"] is None),
            "nominal reads",
        )
        if proof:
            require("extra" in row and SHA.fullmatch(row["sha256"]), "proof digest")
            if tiered or engine.startswith("D-lists"):
                extra = row["extra"]
                if tiered:
                    require(("lists" in extra) == (i == 0), "directory emitted once")
                if i == 0:
                    keys = listing(extra, size, plan, engine)
                    if not tiered:
                        directory = encode(extra["lists"])
                elif not tiered:
                    require(encode(extra["lists"]) == directory, "changed posting directory")
                query = plan["queries"][i]
                target = posting(query)
                # Keep failed answers in the ledger. Only certify agreement
                # with the directory for a complete, oracle-matched scan.
                if verdicts[i] == "completed" and target in keys and query.keys() & {"scan", "reverse"}:
                    require(keys[target]["subjects"] == row["rows"], "admitted posting length")
                if tiered:
                    tier_work(engine, row, keys, plan, i)
                else:
                    coarse_work(extra, keys, target)
            if verdicts[i] == "completed":
                require(
                    folds.setdefault(row["sha256"], row["fold"]) == row["fold"], "inconsistent proof fold"
                )
        else:
            require(row["sha256"] is None and "extra" not in row, "instrumented timing")
    if log:
        require(
            log[0]["open_ns"] + sum(v["ns"] for v in log[1:]) <= raw["resources"]["wall_ns"], "query duration"
        )
    return verdicts


def check_start(start, plan, expected, folds, interrupted):
    arm = expected[2]
    require(
        start["boot"] == plan["boot"]
        and integer(start["trial"])
        and integer(start["slot"])
        and (start["trial"], start["slot"], start["arm"]) == expected,
        "boot or crossed order",
    )
    reader = plan["options"][arm][0]
    engine = {"A": "A-production", "B": "B-independent", "C": "C-shared", "D": "succinct"}.get(reader, reader)
    outcome = process(start["build"], "build")
    size = None
    if outcome == "ok" and ("image" in start or not interrupted):
        size = build(start, plan, engine)
    else:
        require("image" not in start, "image after failed build")
    verdicts = {}
    for phase in ("proof", "time"):
        if phase not in start:
            require(interrupted or outcome != "ok", "unexplained missing phase")
            verdicts[phase] = panel.verdicts(start, phase, plan["gold"])
            continue
        require(outcome == "ok" and size and (phase == "proof" or "proof" in start), "phase after failure")
        outcome = process(start[phase], phase)
        results = answers(start, plan, engine, phase, size, folds)
        verdicts[phase] = results
        if outcome == "ok" and "wrong" in results:
            outcome = "wrong"
    elapsed = sum(start[k]["resources"]["wall_ns"] for k in PHASES if k in start)
    require(
        integer(start["start_ns"])
        and (interrupted or (integer(start["end_ns"]) and start["end_ns"] - start["start_ns"] >= elapsed)),
        "start duration",
    )
    return size, verdicts, "interrupted" if interrupted else outcome


def budget(images):
    """Charge all serialized bytes, including the directory frame, against D."""
    if "D-fixed" not in images:
        return
    base, identity = images["D-fixed"]
    require(base["replicas"] == 0, "replicated base")
    for arm, (size, image) in images.items():
        if arm == "A":
            continue
        delta = size["total"] - base["total"]
        require(0 <= delta <= base["total"] // 25, "four percent auxiliary budget")
        if not delta:
            require(size == base and image == identity, "changed base image")
        elif arm.startswith(("D-lists", "D-tier")):
            # The wrapper adds two u64s and a 32-byte digest to the D image.
            require(
                size["replicas"] > 0
                and size["payload"] == base["payload"]
                and size["navigation"] == base["navigation"]
                and size["framing"] == base["framing"] + 48,
                "list or frame charge",
            )
        else:
            require(arm != "D-paid", "paid image differs from D-fixed")


def check_capture(path, raw):
    stderr = (path / "stderr").read_text(errors="replace")
    require(sha256(stderr.encode()).hexdigest() == raw["stderr"], "stderr mismatch")
    lines = (path / "stdout").read_bytes().splitlines()
    parsed = []
    for line in lines:
        try:
            parsed.append(decode(line))
        except json.JSONDecodeError:
            require(raw["resources"]["status"] != "ok", "malformed output")
            break
    require(encode(parsed) == encode(raw["log"]), "stdout mismatch")


def collect(folder, *, pilot=False, interrupted=False):
    """Read exactly the scheduled starts. Verify raw streams before omitting paths."""
    plan = decode((folder / "plan.json").read_bytes())
    for phase, queries in (("proof", plan["queries"]), ("time", plan["queries"] * 2)):
        require(encode(decode((folder / f"{phase}.json").read_bytes())) == encode(queries), "query file")
    files = {p.name for p in folder.iterdir()} - {"plan.json", "proof.json", "time.json"}
    starts = []
    for trial, slot, arm in schedule(plan):
        name = f"{trial}-{slot}-{arm}"
        if name not in files:
            break
        files.remove(name)
        path = folder / name
        start = decode((path / "result.json").read_bytes())
        require(
            {d.name for d in path.iterdir()} - {"result.json", "image"} == set(PHASES) & start.keys(),
            "unrecorded phase",
        )
        for phase in PHASES:
            if phase not in start:
                continue
            raw = start[phase]
            check_capture(path / phase, raw)
        if "image" in start and (path / "image").exists():
            require(panel.resources.identity(path / "image") == start["image"], "remaining image")
        starts.append(start)
    require(not files, "unexpected start or file")
    unfinished = bool(starts and "end_ns" not in starts[-1])
    pilot = pilot or plan["trials"] == 1
    require(not unfinished or (pilot and interrupted), "unfinished pilot requires --interrupted")
    return dict(plan=plan, starts=starts, pilot=pilot, interrupted=unfinished)


def audit(doc):
    require(doc["schema"] == SCHEMA and doc["panels"], "archive schema")
    names = set()
    host = None
    intervals = []
    report = comparisons.Report()
    for run in doc["panels"]:
        plan, starts = run["plan"], run["starts"]
        require(plan["name"] not in names, "duplicate panel name")
        names.add(plan["name"])
        folds, matched = check_plan(plan, run["pilot"])
        jobs = list(schedule(plan))
        interrupted = run["interrupted"]
        require(
            type(interrupted) is bool
            and 0 < len(starts) <= len(jobs)
            and ((run["pilot"] and interrupted) or len(jobs) == len(starts)),
            "missing starts",
        )
        if not run["pilot"]:
            pin = {k: plan[k] for k in ("boot", "platform", "machine", "binary", "fixture", "seconds")}
            require(host is None or host == pin, "campaign parameters")
            host = pin
        checked, images = {}, {}
        end = 0
        for i, start in enumerate(starts):
            unfinished = interrupted and i == len(starts) - 1
            require(("end_ns" not in start) == unfinished and start["start_ns"] >= end, "overlapping starts")
            end = start.get("end_ns")
            size, verdicts, status = check_start(start, plan, jobs[i], folds, unfinished)
            if size:
                image = size, start["image"]
                require(images.setdefault(start["arm"], image) == image, "unstable image")
            checked[jobs[i]] = start, size, verdicts, status
        if not run["pilot"]:
            intervals.append((starts[0]["start_ns"], end))
        budget(images)
        base = images["D-fixed"][0]["total"] if "D-fixed" in images else None
        report.add_panel(plan, run["pilot"], matched, jobs, checked, base)
    ordered = sorted(intervals)
    require(all(b <= c for (_, b), (c, _) in zip(ordered, ordered[1:])), "overlapping panels")
    return report


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(required=True, dest="action")
    pack = commands.add_parser("pack")
    pack.add_argument("archive", type=Path)
    pack.add_argument("runs", type=Path, nargs="*")
    pack.add_argument("--pilot", type=Path, action="append", default=[])
    pack.add_argument("--interrupted", action="store_true")
    replay = commands.add_parser("audit")
    replay.add_argument("archive", type=Path)
    replay.add_argument("--tables", type=Path)
    replay.add_argument("--sha256", help="expected SHA256 of the uncompressed JSON payload")
    args = parser.parse_args()
    if args.action == "pack":
        panels = [
            collect(path, pilot=path in args.pilot, interrupted=args.interrupted)
            for path in args.runs + args.pilot
        ]
        doc = dict(schema=SCHEMA, panels=panels)
        report = audit(doc)
        payload = encode(doc)
        with args.archive.open("xb") as f:
            f.write(gzip.compress(payload, mtime=0))
    else:
        payload = gzip.decompress(args.archive.read_bytes())
        if args.sha256:
            require(sha256(payload).hexdigest() == args.sha256, "archive digest")
        doc = decode(payload)
        require(encode(doc) == payload, "noncanonical archive")
        report = audit(doc)
        if args.tables:
            report.write(args.tables)
    print(json.dumps(dict(payload_sha256=sha256(payload).hexdigest(), **report.summary()), indent=2))


if __name__ == "__main__":
    main()
