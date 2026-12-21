#!/usr/bin/env python3
"""Fresh-worker, paired CRJ trials. Private traces never enter the sample stream."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
import os
from pathlib import Path
import platform
import re
import sys
import time

from open_metrics import PLANS as OPEN_PLANS

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "wdbench"))
from dispatch import FRAME_POLICIES, FRONTIERS, STRATEGIES, batches, checksum
from run import Budget, TRIPLES, check_body, graph, session
from prepare import cases, digest
from run_queries import canonical

# Registering a research mode must not silently expand a frozen comparison.
DEFAULT_POLICIES = ("main", "disabled", "forward", "reverse", "heuristic", "independent", "paired", "meeting")
POLICIES = ("main", "disabled", *(s for s in STRATEGIES[1:-1] if s != "observe-order"))
FACTORS = {"filter": "1", "retire": "retire", "hub": "hub", "matching": "matching",
           "two": "two", "two_matched": "two_matched"}
BOOT = Path("/proc/sys/kernel/random/boot_id")
FILES = {"http": "triplelight", "ids": "wdbench-ids"}


def require(ok, name):
    if not ok:
        raise ValueError(name)


DIAGONALS = ("base", "walk", "cut", "both", "prune")


def controls(arm):
    """Derive a full fresh worker configuration. No policy inherits another's flags."""
    if arm.startswith("frame-"):
        policy, separator, frontier = arm.removeprefix("frame-").partition("+")
        require(policy in FRAME_POLICIES, "unknown frame policy")
        settings = controls("meeting") | dict(frame=policy)
        if separator:
            require(policy in ("meeting", "carry") and frontier in FRONTIERS,
                    "unknown frontier consumer")
            settings.update(frontier=frontier)
        return settings
    strip = re.fullmatch(r"(retire|hub|two)(\+)?@([1-9][0-9]{0,8})", arm)
    diagonal = arm.removeprefix("diagonal-") if arm.startswith("diagonal-") else None
    support = arm.removeprefix("support-") if arm.startswith("support-") else None
    bridge = arm.removeprefix("bridge-") if arm.startswith("bridge-") else None
    domain = arm.removeprefix("domain-") if arm.startswith("domain-") else None
    closed = arm.removeprefix("closed-") if arm.startswith("closed-") else None
    open_plan = arm.removeprefix("open-") if arm.startswith("open-") else None
    fan = re.fullmatch(r"(relay-)?fan-(plain|single|exact|restrict|bag|prefix|online|rescan|rescan-all)", arm)
    queued = re.fullmatch(r"(bag|prefix|rescan|rescan-all)-((?:solo|sink)[14]|bid[14]-(?:items|events|1|4|16)|cycle-(?:transfer|descent|both|priced|anchor|reserve)[14])", arm)
    if queued:
        return dict(controls(queued[2]), factor="fan-" + queued[1])
    factor = FACTORS.get(arm)
    slots, retire = None, False
    if arm in ("guard-star", "guard-shared"):
        return dict(controls("disabled"), disjoint="1" if arm == "guard-star" else "shared")
    if arm in ("integrated", "extended"):
        return dict(crj="auto", factor=None, diagonal=None, strip=None, strip_retire=False, open=None,
                    support="bits", closed="components", domain=None, bridge="bits" if arm == "extended" else None)
    if support is not None:
        require(support in ("bits", "scalar"), "unknown support policy")
    elif domain is not None:
        require(domain in ("bits", "scalar"), "unknown endpoint domain policy")
        factor = "1"
    elif bridge is not None:
        require(bridge in ("bits", "scalar"), "unknown bridge policy")
    elif closed is not None:
        require(closed in ("domain", "vertices", "components", "count", "packed", "grouped",
                           "interval", "regular", "compressed"), "unknown closed policy")
    elif strip:
        slots = int(strip[3])
        require(slots >= 2, "a capped search needs at least two slots")
        factor, retire = strip[1], bool(strip[2])
    elif open_plan is not None:
        require(open_plan in OPEN_PLANS,
                "unknown open policy")
    elif diagonal is not None:
        require(diagonal in DIAGONALS, "unknown return certificate")
    elif fan:
        factor = "1" if fan[2] == "plain" else "fan-" + fan[2]
    elif arm == "meeting_filter":
        factor = "1"
    else:
        require(arm == "auto" or arm in POLICIES or arm in FACTORS, "unknown policy")
    if arm in ("main", "disabled"):
        crj = None
    elif fan:
        crj = "relay-meeting" if fan[1] else "meeting"
    elif open_plan or support or closed or bridge or domain or diagonal is not None or arm == "meeting_filter":
        crj = "meeting"
    else:
        crj = "paired" if factor else arm
    return dict(crj=crj, factor=factor, diagonal=diagonal, strip=slots, strip_retire=retire, open=open_plan,
                support=support, closed=closed, bridge=bridge, domain=domain)


def inputs(args):
    if args.wd:
        cohort = args.suite.read_bytes()
        selected = json.loads(cohort)
        pool = {case.key: case for case in cases(args.wd, "full")}
        require(0 < len(selected) == len(set(selected)) and set(selected) <= pool.keys(), "invalid cohort")
        args.expected_triples = TRIPLES
        return graph(False) | dict(cohort_sha256=digest(cohort)), [
            (name, pool[name].query, pool[name].variables, None) for name in selected
        ]
    raw = (args.suite / "manifest.json").read_bytes()
    meta = json.loads(raw)
    require(meta["format"] == "crj-workloads-v1", "bad suite")
    require(checksum(args.suite / "graph.nt") == meta["graph_sha256"], "graph drift")
    pinned = json.loads((HERE / "workloads/registration.json").read_bytes())["splits"]
    split = meta["split"]
    if split in pinned:
        require(digest(raw) == pinned[split]["manifest_sha256"], "registered input drift")
    queries = []
    for case in meta["cases"]:
        query = (args.suite / "queries" / (case["id"] + ".rq")).read_bytes()
        require(digest(query) == case["query_sha256"] and b"\n" not in query, "query drift")
        queries.append((case["id"], query, set(case["variables"]), case))
    args.expected_triples = meta["triples"]
    return dict(split=split, workload_sha256=digest(raw), graph_sha256=meta["graph_sha256"]), queries


def process(pid):
    """Cumulative high-water memory and CPU. Per-attempt cgroup deltas are separate."""
    root = Path("/proc") / str(pid)
    if not root.is_dir():
        return {}
    try:
        status = (root / "status").read_text().splitlines()
        user, system = (root / "stat").read_text().rsplit(")", 1)[1].split()[11:13]
        peak = next(int(x.split()[1]) for x in status if x.startswith("VmHWM:"))
        return dict(cpu_ticks=int(user) + int(system), hwm_bytes=peak * 1024)
    except (FileNotFoundError, ProcessLookupError, StopIteration):
        return {}


def attempt(worker, data, max_rows):
    name, query, variables, expected = data
    sample, body = worker.ask(query)
    if worker.proc:
        sample.update(process(worker.proc.pid))
    if body is not None:
        sample.update(check_body(body, variables, max_rows, sample.get("id_rows")))
        sample["bytes"] = len(body)
        if expected and sample["status"] == "ok":
            if sample["typed"] != expected["typed"] or canonical(body, True) != expected["ordered"]:
                sample["status"] = "mismatch"
    return dict(id=name, **sample)


def schedule(policies, blocks):
    """A complete mirrored block gives every policy the same mean start position."""
    for i in range(blocks):
        shift = i % len(policies)
        order = policies[shift:] + policies[:shift]
        yield from ((i, arm) for arm in [*order, *order[::-1]])


def run(args):
    identity, queries = inputs(args)
    boot = BOOT.read_bytes() if BOOT.is_file() else b""
    binary = FILES[args.mode]
    variants = {"main": args.main / binary, "release": args.release / binary}
    args.output.mkdir()
    manifest = dict(format="crj-trials-v1", dataset=identity, expected_triples=args.expected_triples,
                    query_sha256={k: digest(q) for k, q, _, _ in queries},
                    boot_sha256=digest(boot) if boot else None, kernel=platform.release(),
                    mode=args.mode, binaries={k: checksum(p) for k, p in variants.items()},
                    store=checksum(args.store / "MANIFEST"), cache_mib=args.cache_mb,
                    memory_mib=args.memory_mb, stats=False, threads=int(os.environ["RAYON_NUM_THREADS"]),
                    max_rows=args.max_rows, max_bytes=args.max_bytes, timeout_s=args.timeout, grace_s=args.grace,
                    tick_hz=os.sysconf("SC_CLK_TCK"), cgroup_v2=args.cgroup.controls if args.cgroup else None,
                    timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), runs=args.runs,
                    warmups=args.warmups, diagnostics=args.diagnostics, schedule=[])
    order = ([(0, arm) for arm in args.policies] if args.diagnostics else
             list(schedule(args.policies, args.blocks)))
    if args.cache_pair:
        require(not args.diagnostics and args.runs == args.warmups == len(queries) == 1,
                "a cache pair needs exactly one query, one first request and one repeat")
        manifest["cache_pair"] = "evict-before-start-v1"
    manifest["schedule"] = order
    settings = {arm: controls(arm) for arm in args.policies}
    manifest["policy_controls"] = settings
    manifest["factor_policy"] = {a: c["factor"] for a, c in settings.items() if c["factor"]}
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    counts = Counter()
    with (args.output / "samples.jsonl").open("x") as out:
        for start, (block, arm) in enumerate(order):
            if boot:
                require(boot == BOOT.read_bytes(), "boot changed")
            print(start, block, arm, flush=True)
            exe = variants["main" if arm == "main" else "release"]
            args.disjoint = None
            # Optional controls are absent from pre-frame manifests.
            args.frame = settings[arm].get("frame")
            args.frontier = settings[arm].get("frontier")
            args.frame_order = bool(args.frame and args.diagnostics)
            vars(args).update(settings[arm])
            modes = {"hub": ("hub",), "matching": ("hub",), "two": ("two",), "two_matched": ("two",)}
            with ExitStack() as stack:
                logs = {}
                channels = {"dispatch": ("events", True), "factor": ("factor", args.factor or args.crj == "auto"),
                            "support": ("support", args.support), "closed": ("closed", args.closed),
                            "bridge": ("bridge", args.bridge), "domain": ("domain", args.domain),
                            "open": ("open", args.open)}
                for key, (file, enabled) in channels.items():
                    target = None
                    if args.diagnostics and enabled:
                        target = args.output.resolve() / f"{file}-{start}.jsonl"
                        logs[key] = stack.enter_context(target.open("x+b"))
                    setattr(args, key + "_path", target)
                worker = stack.enter_context(session(args.mode, exe.resolve(), args))
                if args.cache_pair:
                    # Includes readiness and the HTTP cardinality check. No system-wide eviction.
                    from layout_trials import evict
                    residency = []
                    for _ in range(3):
                        residency.append(evict(args.store))
                        if residency[-1] == 0:
                            break
                    started = time.perf_counter_ns()
                    worker.start()
                    startup_ns = time.perf_counter_ns() - started
                for query in queries:
                    for repeat in range(-args.warmups, args.runs):
                        sample = attempt(worker, query, args.max_rows)
                        if args.cache_pair and repeat == -1:
                            sample.update(resident_bytes=residency, startup_ns=startup_ns)
                        for key, log in logs.items():
                            if key == "dispatch":
                                sample["batches"] = list(batches(log, args.crj, extra_modes=modes.get(args.factor, ())))
                            else:
                                sample[key + "_stats"] = [json.loads(line) for line in log]
                        counts[sample["status"]] += 1
                        row = dict(block=block, worker=start, arm=arm, repeat=repeat, **sample)
                        print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
    require(all(checksum(p) == manifest["binaries"][k] for k, p in variants.items()), "worker drift")
    require(checksum(args.store / "MANIFEST") == manifest["store"], "base changed")
    receipt = dict(counts=counts, digests={p.name: checksum(p) for p in sorted(args.output.iterdir())})
    (args.output / "complete.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(counts))
    return 1 if counts["mismatch"] or counts["invalid_answer"] else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("suite", "store", "output"):
        p.add_argument(field, type=Path)
    for field in ("main", "release"):
        p.add_argument("--" + field, type=Path, required=True)
    p.add_argument("--wd", type=Path, help="WDBench checkout when suite contains frozen IDs")
    p.add_argument("--mode", choices=FILES, required=True)
    p.add_argument("--policies", nargs="+", default=list(DEFAULT_POLICIES),
                   help="Standard policies, guard-star, guard-shared, frame-{control,advance,range,direct,meeting,packed,carry}, frame-{meeting,carry}+{ordered,bracket,both,limited,rank,adaptive}, auto, integrated, extended, domain-{scalar,bits}, bridge-{scalar,bits}, support-{scalar,bits}, closed-{domain,vertices,components,count,packed,grouped,interval,regular,compressed}, meeting_filter, diagonal-{base,walk,cut,both,prune}, or "
                        "retire, hub or two followed by @K for K slots, +@K for row retirement. "
                        "Ordered fan inputs fan-{bag,prefix,online,rescan,rescan-all} or {bag,prefix,rescan,rescan-all}-STAGED. Open-star ablations open-{witness,overlap,count,pivot,lazy,compact,chain,cover,recover,reciprocal,orbit}.")
    for field, default in (("blocks", 2), ("warmups", 2), ("runs", 7), ("cache-mb", 6144), ("memory-mb", 1024),
                           ("timeout", 60), ("grace", 2), ("max-rows", 100000), ("max-bytes", 32 << 20)):
        p.add_argument("--" + field, type=int, default=default)
    p.add_argument("--cache-pair", action="store_true",
                   help="Linux. Evict and measure store residency before each fresh one-query worker. "
                        "Pass --warmups 1 --runs 1 for a first request and its repeat.")
    p.add_argument("--diagnostics", action="store_true", help="one untimed pass per policy")
    p.add_argument("--cgroup-parent", type=Path)
    p.add_argument("--cgroup-memory-mb", type=int, default=12288)
    args = p.parse_args(argv)
    if args.diagnostics:
        args.runs, args.blocks, args.warmups = 1, 1, 0
    args.startup_timeout = 300
    args.cgroup = Budget(args.cgroup_parent, args.cgroup_memory_mb) if args.cgroup_parent else None
    require(not args.wd or args.cgroup, "billion-scale trials require a cgroup")
    require(len(set(args.policies)) == len(args.policies), "repeated policy")
    require(min(args.runs, args.blocks, args.timeout, args.memory_mb, args.cache_mb, args.max_rows,
                args.max_bytes) > 0 and min(args.grace, args.warmups) >= 0, "invalid trial limits")
    for arm in args.policies:
        controls(arm)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
