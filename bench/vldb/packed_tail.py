#!/usr/bin/env python3
"""Reproduce the controlled tail-join ablation on a deterministic RDF graph.

'prepare' writes a fresh graph, SPARQL suite and independent typed answer
digests. Build that graph once per storage layout. 'bench' keeps the exact
base fixed across query modes, uses the same executable for every ablation,
and separately reports a fresh main executable when supplied.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import time
import tempfile

import modes
import packed_multi
import packed_seed
from run_queries import canonical, load_queries, measure, server

ARMS = ("off", "decoded", "stream", "reuse", "full")
LAYOUTS = ("dense", "sparse", "adaptive")
NS = "urn:tail:"
NEEDLE_STRIDE = 1021


def node(i):
    return f"{NS}x{i:012d}"


def graph(n, needles=False):
    for i in range(n):
        x = node(i)
        for predicate in ["all", "dense", "even" if i % 2 == 0 else "odd"]:
            yield x, predicate, NS + "yes"
        for predicate, stride in [("third", 3), ("skew", 23), ("sparse", 47), ("rarer", 53)]:
            if i % stride == 0:
                yield x, predicate, NS + "yes"
        if needles:
            if i % NEEDLE_STRIDE == 0:
                yield x, "needle", NS + "yes"
            if i <= (n - 1) // NEEDLE_STRIDE:
                yield x, "cluster", NS + "yes"
        if i < 37:
            yield x, "tiny", NS + "yes"
        if (i * 104729 + 13) % 131 < 63:
            yield x, "holes", NS + "yes"
        if i % 5 == 0:
            yield NS + "origin", "reverse", x
        yield x, "leaf", NS + "first"
        if i % 4 == 0:
            yield x, "leaf", NS + "second"


def answers(n, needles=False):
    def count(value):
        row = {"n": {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer",
                     "value": str(value)}}
        return canonical(json.dumps({"head": {"vars": ["n"]}, "results": {"bindings": [row]}}), False)

    # Arithmetic oracle for the generated instance. Each x satisfying
    # both even and third is a multiple of 6. Its leaf has multiplicity
    # two precisely on multiples of 12. Repeating the same ground predicate filter does not square its cardinality.
    def multiples(k):
        return (n - 1) // k + 1

    def rows(bag):
        h = hashlib.sha256(json.dumps(["x"]).encode())
        length = 0
        for i in range(0, n, 6):
            copies = 1 + int(bag and i % 12 == 0)
            row = [{"type": "uri", "value": node(i)}]
            h.update((b"\n" + json.dumps(row, sort_keys=True, separators=(",", ":")).encode()) * copies)
            length += copies
        return [length, h.hexdigest()]

    total = multiples(6) + multiples(12)
    holes = sum((i * 104729 + 13) % 131 < 63 for i in range(0, n, 2))
    result = {
        "01-dense": count(n),
        "02-holes": count(holes),
        "03-strided": count(multiples(6)),
        "04-disjoint": count(0),
        "05-three": count(multiples(30)),
        "06-repeated": count(multiples(2)),
        "07-leaf": count(total),
        "08-hidden": count(total),
        "09-distinct-count": count(multiples(6)),
        "10-emit": rows(False),
        "11-bag": rows(True),
        "12-distinct": rows(False),
        "13-sparse": count(multiples(47)),
        "14-skew": count(multiples(23)),
        "15-tiny": count((min(n, 37) + 1) // 2),
        "16-sparse-pair": count(multiples(47 * 53)),
        "17-mixed": count(multiples(4 * 47)),
        "18-sparse-three": count(multiples(4 * 47 * 53)),
        "19-skew-sparse": count(multiples(23 * 53)),
    }
    if needles:
        result.update({
            "20-scattered": count(multiples(NEEDLE_STRIDE)),
            "21-clustered": count(multiples(NEEDLE_STRIDE)),
            "22-half": count(multiples(2 * NEEDLE_STRIDE)),
            "23-reverse": count(multiples(5 * NEEDLE_STRIDE)),
            "24-misses": count(multiples(NEEDLE_STRIDE) - multiples(2 * NEEDLE_STRIDE)),
        })
    return result


def queries(needles=False):
    def query(names, select="(COUNT(*) AS ?n)", leaf=None):
        extra = {"reverse": ":origin :reverse ?x", "fourth": "?x :leaf :second"}
        patterns = [extra.get(p, f"?x :{p} :yes") for p in names.split()]
        if leaf:
            patterns.append(f"?x :leaf {leaf}")
        body = " . ".join(patterns)
        return f"PREFIX : <{NS}>\nSELECT {select} WHERE {{ {body} }}\n"

    result = {
        "01-dense": query("all dense"),
        "02-holes": query("even holes"),
        "03-strided": query("even third"),
        "04-disjoint": query("even odd"),
        "05-three": query("even third reverse"),
        "06-repeated": query("even even"),
        "07-leaf": query("even third", leaf="?y"),
        "08-hidden": query("even third", leaf="[]"),
        "09-distinct-count": query("even third", "(COUNT(DISTINCT ?x) AS ?n)", "?y"),
        "10-emit": query("even third", "?x"),
        "11-bag": query("even third", "?x", "?y"),
        "12-distinct": query("even third", "DISTINCT ?x", "?y"),
        "13-sparse": query("all sparse"),
        "14-skew": query("all skew"),
        "15-tiny": query("even tiny"),
        "16-sparse-pair": query("sparse rarer"),
        "17-mixed": query("sparse fourth"),
        "18-sparse-three": query("sparse rarer fourth"),
        "19-skew-sparse": query("skew rarer"),
    }
    if needles:
        result.update({
            "20-scattered": query("all needle"),
            "21-clustered": query("all cluster"),
            "22-half": query("even needle"),
            "23-reverse": query("reverse needle"),
            "24-misses": query("odd needle"),
        })
    return result


def prepare(root, n, needles=False):
    suite = root / "queries"
    suite.mkdir(parents=True)
    triples = 0
    with (root / "input.nt").open("x") as out:
        for s, p, o in graph(n, needles):
            out.write(f"<{s}> <{NS}{p}> <{o}> .\n")
            triples += 1
    for name, text in queries(needles).items():
        (suite / f"{name}.rq").write_text(text)
    info = dict(items=n, triples=triples, answers=answers(n, needles))
    if needles:
        info["needles"] = True
    (root / "expected.json").write_text(json.dumps(info, indent=2) + "\n")
    print(n, "centers", triples, "triples")


@contextmanager
def setting(arm, seed=None, filter_mode=None, trace=False, multi=None, borrow=False, search="restart", fetch="off"):
    keys = ("TL_PACKED_TRACE", "TL_PACKED_TAIL", "TL_PACKED_LAYOUT", "TL_PACKED_BGP", "TL_PACKED_FILTER",
            "TL_PACKED_ORDER", "TL_PACKED_MULTI", "TL_PACKED_BORROW", "TL_PACKED_SEARCH", "TL_PACKED_FETCH")
    saved = {k: os.environ.get(k) for k in keys}
    try:
        for key in keys:
            os.environ.pop(key, None)
        if trace:
            os.environ["TL_PACKED_TRACE"] = "1"
        if arm == "plain":
            os.environ["TL_PACKED_BGP"] = "plain"
        elif arm not in ("off", "main"):
            if seed:
                os.environ["TL_PACKED_BGP"] = seed
            if borrow:
                os.environ["TL_PACKED_BORROW"] = "1"
            os.environ["TL_PACKED_SEARCH"] = search
            os.environ["TL_PACKED_FETCH"] = fetch
            if multi:
                os.environ["TL_PACKED_MULTI"] = multi
            if filter_mode:
                os.environ["TL_PACKED_FILTER"] = filter_mode
            layout, mode = arm.split("-")
            os.environ["TL_PACKED_TAIL"] = mode
            os.environ["TL_PACKED_LAYOUT"] = layout
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def bench(args):
    info = json.loads((args.directory / "expected.json").read_text())
    suite = load_queries(str(args.directory / "queries"))
    needles = info.get("needles", False)
    if dict(suite) != queries(needles) or info["answers"] != answers(info["items"], needles):
        raise ValueError("suite or reference answers changed")
    if args.prime:
        if not args.multi or args.isolated:
            raise ValueError("--prime requires --multi in one process per suite")
        base = dict(suite)
        priming = [(name, base[name]) for name in packed_multi.PRIME]
        priming_answers = {name: info["answers"][name] for name, _ in priming}
    if args.multi:
        if not needles or args.seed:
            raise ValueError("multi-list suite requires --needles and excludes --seed")
        suite, info["answers"] = packed_multi.suite(info["items"], NS, node, NEEDLE_STRIDE)
    if args.seed:
        suite, info["answers"] = packed_seed.suite(info["items"], NS, node)
    binary = {"candidate": args.release.resolve()}
    if args.only:
        chosen = set(args.only)
        suite = [(k, v) for k, v in suite if k in chosen]
        if chosen != {k for k, _ in suite}:
            raise ValueError("unrecognized query")
        info["answers"] = {k: info["answers"][k] for k, _ in suite}
    if args.prime:
        suite = priming + suite
        info["answers"] = priming_answers | info["answers"]
        info["prologue"] = list(priming_answers)
    arms = ["off"] if "off" in args.arms else []
    if args.seed:
        arms.append("plain")
    arms.extend(f"{layout}-{arm}" for layout in args.layouts for arm in args.arms if arm != "off")
    if args.baseline:
        binary["main"] = args.baseline.resolve()
        arms.insert(0, "main")
    names = sorted({"triplelight" if m == "http" else "examples/embedded_bench" for m in args.modes})
    if args.diagnostics and "triplelight" not in names:
        names.append("triplelight")
    boot = Path("/proc/sys/kernel/random/boot_id")
    stamp = boot.read_text().strip() if boot.exists() else None
    report = dict(
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        kernel=platform.release(), host=platform.machine(), boot=stamp,
        binaries={k: {n: modes.sha256(path / n) for n in names} for k, path in binary.items()},
        manifest_sha256=modes.sha256(args.store / "MANIFEST"),
        query_sha256={k: hashlib.sha256(q.encode()).hexdigest() for k, q in suite},
        stats=True, cache_mib=6144, rayon_threads=os.environ.get("RAYON_NUM_THREADS"),
        cache_scope="fresh process per query" if args.isolated else "fresh process per suite",
        os_pages="uncontrolled", packed_source=os.environ.get("TL_PACKED_SOURCE", "off"),
        packed_gaps=os.environ.get("TL_PACKED_GAPS", "off"),
        bgp_seed=args.seed, filter_mode=args.filter, multi=args.multi, borrow=args.borrow, search=args.search, fetch=args.fetch, reference=info, attempts=[],
    )
    args.output.touch(exist_ok=False)

    def save():
        args.output.write_text(json.dumps(report, indent=2) + "\n")

    failures = 0
    for mode in args.modes:
        for turn in range(args.passes):
            for arm in arms[::1 if turn % 2 == 0 else -1]:
                attempt = dict(mode=mode, turn=turn, arm=arm, success=False)
                report["attempts"].append(attempt)
                save()
                print(mode, turn, arm, flush=True)
                release = binary["main" if arm == "main" else "candidate"]
                try:
                    if stamp and boot.read_text().strip() != stamp:
                        raise RuntimeError("boot changed")
                    result = attempt["queries"] = {}
                    with setting(arm, args.seed, args.filter, multi=args.multi, borrow=args.borrow, search=args.search, fetch=args.fetch):
                        groups = [[item] for item in suite] if args.isolated else [suite]
                        for group in groups:
                            result.update(modes.measure(release, args.store, mode, group, args.runs))
                            save()
                    actual = {k: r["rows_sha256"] for k, r in result.items()}
                    if actual != info["answers"]:
                        raise ValueError(f"answer mismatch {sorted(k for k in info['answers'] if actual.get(k) != info['answers'][k])}")
                    attempt["success"] = True
                except Exception as err:
                    failures += 1
                    attempt["failure"] = f"{type(err).__name__} in {mode}/{turn}/{arm}"
                    print(err, flush=True)
                save()
        for name, _ in suite:
            values = []
            for arm in arms:
                samples = [a["queries"][name]["median_ms"] for a in report["attempts"]
                           if a["success"] and a["mode"] == mode and a["arm"] == arm]
                values.append(f"{arm}={statistics.median(samples):.4f}" if len(samples) == args.passes else f"{arm}=failed")
            print(mode, name, *values, flush=True)
    if failures:
        raise SystemExit(f"{failures} failed attempts")
    if args.diagnostics:
        coverage = report["diagnostics"] = {}
        for arm in arms:
            if arm in ("main", "off"):
                continue
            checks = coverage[arm] = {}
            with setting(arm, args.seed, args.filter, trace=True, multi=args.multi, borrow=args.borrow, search=args.search, fetch=args.fetch), tempfile.TemporaryFile() as log:
                with server(binary["candidate"] / "triplelight", args.store, True, plan_log=log) as (url, _):
                    def events(prefix):
                        end = os.fstat(log.fileno()).st_size
                        data = os.pread(log.fileno(), end - events.position, events.position)
                        events.position = end
                        return [s for s in data.decode(errors="replace").splitlines() if s.startswith(prefix)]

                    events.position = 0
                    checks["pools"] = events("packed_pool ")
                    for name, text in suite:
                        sample = measure(url, text, 1)
                        if sample["rows_sha256"] != info["answers"][name]:
                            raise ValueError(f"answer mismatch {arm} {name} diagnostic")
                        checks[name] = events(("packed_intersection ", "packed_workspace ", "packed_access ", "packed_unary ", "packed_gap_mask ",
                                               "packed_tail ", "packed_seed ", "packed_filter ", "packed_multi ", "packed_scratch ", "packed_carry ", "packed_progressive ", "packed_directory ", "packed_fetch "))
                        save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--items", type=int, default=131072)
    make.add_argument("--needles", action="store_true", help="add scattered and clustered candidates")
    run = sub.add_parser("bench")
    run.add_argument("directory", type=Path)
    run.add_argument("store", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--release", type=Path, required=True)
    run.add_argument("--baseline", type=Path)
    run.add_argument("--diagnostics", action="store_true",
                     help="run a separate untimed HTTP trace after all timings")
    run.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS)
    run.add_argument("--layouts", nargs="+", choices=LAYOUTS, default=["adaptive"])
    run.add_argument("--filter", choices=("sweep", "fence", "carry", "progressive", "target", "adaptive", "hybrid"),
                     help="apply a bounded streaming filter to small or skewed tail pairs")
    run.add_argument("--multi", choices=("off", "window", "feedback", "carry", "progressive", "adaptive"),
                     help="multi-list shrinking mask suite using the --needles fixture")
    run.add_argument("--search", choices=("restart", "resume", "gallop"), default="restart",
                     help="locate ascending candidate words in the block directory")
    run.add_argument("--fetch", choices=("off", "exact", "twice", "quad"), default="off",
                     help="group disjoint frame reads under a bounded byte multiplier")
    run.add_argument("--prime", action="store_true",
                     help="run the same seven ordinary posting queries before every multi-list arm")
    run.add_argument("--borrow", action="store_true", help="allow one scratch loan from a sibling index")
    run.add_argument("--seed", choices=("packed", "adaptive"),
                     help="use multi-column seed suite and include a plain intersection control")
    run.add_argument("--only", nargs="+")
    run.add_argument("--modes", nargs="+", choices=("http", "owned", "ids"), default=["http", "owned", "ids"])
    run.add_argument("--isolated", action="store_true", help="restart for each query without evicting OS pages")
    run.add_argument("--runs", type=int, default=7)
    run.add_argument("--passes", type=int, default=2)
    args = parser.parse_args()
    if args.command == "prepare":
        if not 32768 <= args.items <= 10**12:
            parser.error("need 32768 to 10^12 centers")
        prepare(args.directory, args.items, args.needles)
    else:
        choices = (args.modes, args.arms, args.layouts)
        if min(args.runs, args.passes) < 1 or any(len(set(x)) != len(x) for x in choices):
            parser.error("need distinct modes, arms and layouts and positive runs and passes")
        if not (args.store / "MANIFEST").is_file() or (args.store / "CURRENT").exists():
            parser.error("use an immutable build-disk base")
        bench(args)


if __name__ == "__main__":
    main()
