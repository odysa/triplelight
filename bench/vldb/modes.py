#!/usr/bin/env python3
"""Compare fully drained HTTP, owned embedded results and embedded IDs on one base."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import tempfile
import time

if __package__:
    from .run_queries import canonical, load_queries, run, server
else:
    from run_queries import canonical, load_queries, run, server


def sha256(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def embedded(binary, store, mode, queries, runs, work):
    # Database::open writes a lock, WAL and optimizer statistics. Never open
    # the original bare base as a writable store or reuse another run's stats.
    root = work / "db"
    shutil.copytree(store, root / "base-0")
    (root / "CURRENT").write_text("base-0\n")
    return run_embedded(binary, root, mode, queries, runs, work)


def run_embedded(binary, root, mode, queries, runs, work, *, timeout=1800):
    """Run a benchmark binary against a prepared database and check every exported result."""
    out = work / "answers"
    cmd = [binary, root, mode, str(runs), out]
    for index, (_, query) in enumerate(queries):
        request = work / f"{index}.rq"
        request.write_text(query)
        cmd.append(request)
    lines = subprocess.check_output(cmd, text=True, timeout=timeout).splitlines()
    if len(lines) != len(queries) * (runs + 2):
        raise RuntimeError("missing embedded samples")
    samples = [[None] * (runs + 2) for _ in queries]
    drops = [[None] * (runs + 2) for _ in queries]
    row_counts = [set() for _ in queries]
    for line in lines:
        i, sample, count, ns, drop_ns = map(int, line.split())
        samples[i][sample] = ns / 1e6
        drops[i][sample] = drop_ns / 1e6
        row_counts[i].add(count)
    results = {}
    for i, (name, query) in enumerate(queries):
        times = samples[i]
        bodies = sorted(out.glob(f"{i}-*.json"))
        if not bodies or None in times:
            raise RuntimeError(f"incomplete runs for {name}")
        answer = None
        for body in bodies:
            check = canonical(body.read_bytes(), "ORDER BY" in query.upper())
            if row_counts[i] != {check[0]} or (answer is not None and answer != check):
                raise RuntimeError(f"embedded answer changed for {name}")
            answer = check
            body.unlink()
        results[name] = dict(rows_sha256=answer, warmup_ms=times[:2], timed_ms=times[2:],
                             median_ms=statistics.median(times[2:]), drop_ms=drops[i][2:])
        print(mode, name, answer[0], round(results[name]["median_ms"], 3), flush=True)
    return results


def measure(release, store, mode, queries, runs, *, stats=True):
    with tempfile.TemporaryDirectory() as tmp:
        if mode == "http":
            path = Path(tmp) / "http.json"
            with server(release / "triplelight", store, stats) as (url, pid):
                run(url, pid, queries, path, runs)
            return json.loads(path.read_text())
        return embedded(release / "examples/embedded_bench", store, mode, queries, runs, Path(tmp))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", help=".rq directory or synthetic:bsbm/lubm/watdiv/rankings")
    parser.add_argument("store", type=Path, help="immutable build-disk output")
    parser.add_argument("output", type=Path)
    parser.add_argument("--release", type=Path, default=Path("target/release"))
    parser.add_argument("--baseline", type=Path, help="second release directory for an ABBA comparison")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--modes", nargs="+", choices=["http", "owned", "ids"], default=["http", "owned", "ids"])
    parser.add_argument("--no-stats", dest="stats", action="store_false",
                        help="disable statistics on both sides of an HTTP-only comparison")
    args = parser.parse_args(argv)
    if not args.stats and args.modes != ["http"]:
        parser.error("--no-stats requires --modes http because embedded_bench waits for statistics")
    queries = load_queries(args.suite)
    if not queries or args.runs < 1 or len(set(args.modes)) != len(args.modes):
        parser.error("need SELECT queries, a positive run count and distinct modes")
    if not (args.store / "MANIFEST").is_file() or (args.store / "CURRENT").exists():
        parser.error("provide the output of build-disk")
    releases = {"B": args.release.resolve()}
    if args.baseline:
        releases["A"] = args.baseline.resolve()
    boot = Path("/proc/sys/kernel/random/boot_id")
    names = set("triplelight" if m == "http" else "examples/embedded_bench" for m in args.modes)
    report = dict(
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        kernel=platform.release(), boot=boot.read_text().strip() if boot.exists() else None,
        manifest_sha256=sha256(args.store / "MANIFEST"),
        binaries={tag: {n: sha256(path / n) for n in sorted(names)} for tag, path in releases.items()},
        query_sha256={k: hashlib.sha256(q.encode()).hexdigest() for k, q in queries},
        stats=args.stats, cache_mib=6144, queries={},
    )
    for mode in args.modes:
        for tag in "ABBA" if args.baseline else "B":
            print(mode, tag, flush=True)
            results = measure(releases[tag], args.store, mode, queries, args.runs, stats=args.stats)
            for name, sample in results.items():
                answer = sample.pop("rows_sha256")
                row = report["queries"].setdefault(name, {"answer": answer})
                if answer != row["answer"]:
                    raise RuntimeError(f"answer mismatch {name} {tag} {mode}")
                sample.pop("cache_entries_after_clear", None)
                row.setdefault(mode, {}).setdefault(tag, []).append(sample)
            args.output.write_text(json.dumps(report, indent=2) + "\n")
    for name, row in report["queries"].items():
        for mode in args.modes:
            medians = [statistics.median(s["median_ms"] for s in starts)
                       for _, starts in sorted(row[mode].items())]
            print(name, mode, " → ".join(f"{v:.3f} ms" for v in medians))


if __name__ == "__main__":
    main()
