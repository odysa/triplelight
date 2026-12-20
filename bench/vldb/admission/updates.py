#!/usr/bin/env python3
"""ABBA embedded query latency after sparse and clustered updates to a warm base."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import time

from cases import XSD, binding, oracle
from run import canonical, compare, sha256

PAGE = 4096
CLUSTER = 64
FULL = ("SELECT ?k (COUNT(*) AS ?n) (SUM(?v) AS ?total) (AVG(?v) AS ?avg) "
        "WHERE { ?s <urn:pair:k> ?k . ?s <urn:pair:v> ?v } GROUP BY ?k")


def pair(i):
    return (i * 13 + i // 101) % 64, (i * 7 + i // 17) % 13 - 6


def edge(i, side, value):
    return f'<urn:s:{i:012d}> <urn:pair:{side}> "{value}"^^<{XSD}integer> .\n'


def generate(path, n):
    with path.open("w", encoding="ascii", newline="\n", buffering=1 << 20) as out:
        for i in range(n):
            k, v = pair(i)
            out.write(edge(i, "k", k))
            out.write(edge(i, "v", v))


def offsets(first, n, pages, width):
    """Center every cluster in an actual dictionary page, using the measured first ID."""
    anchors = range((PAGE // 2 - first) % PAGE, n - CLUSTER + 1, PAGE)
    if pages > len(anchors):
        raise ValueError("not enough subject pages")
    return [anchors[j * len(anchors) // pages] + d for j in range(pages) for d in range(width)]


def patch(groups, edits):
    # Each replacement increments one integer. Key membership and cardinality
    # are fixed, so the independent bag oracle only needs to adjust group sums.
    after = {k: list(state) for k, state in groups.items()}
    remove, add = [], []
    for i in edits:
        k, v = pair(i)
        remove.append(edge(i, "v", v))
        add.append(edge(i, "v", v + 1))
        after[k][1] += 1
    text = "DELETE DATA {\n" + "".join(remove) + "}; INSERT DATA {\n" + "".join(add) + "}\n"
    return text if edits else "", after


def answer(groups, excluded=None):
    rows = [binding(k, *values) for k, values in groups.items() if k != excluded]
    body = dict(head={"vars": ["k", "n", "total", "avg"]}, results={"bindings": rows})
    return canonical(json.dumps(body), ordered=False)


def checked_run(stdout, before, after, edits, excluded):
    expected = [("base", before)] * 3 + [("update", None)]
    expected.extend(("request", answer(after, k)) for k in excluded)
    expected.extend([("held", before), ("latest", answer(after))])
    result = dict(base=[], request=[])
    for line, (phase, want) in zip(stdout.splitlines(), expected, strict=True):
        label, ns, count, body = line.split("\t", 3)
        if label != phase or int(ns) < 0:
            raise RuntimeError(f"bad driver sample for {phase}")
        ms = int(ns) / 1e6
        if phase == "update":
            if int(count) != 2 * edits or body != "true":
                raise RuntimeError(f"wrong mutation count or optimizer statistics unavailable: {line}")
            result.update(update_ms=ms, changed_triples=int(count))
            continue
        actual = canonical(body, ordered=False)
        if actual != want or int(count) != want[0]:
            raise RuntimeError(f"{phase} typed answer {actual} differs from oracle {want}")
        sample = dict(ms=ms, answer=actual)
        if phase in ("held", "latest"):
            result[phase] = sample
        else:
            result[phase].append(sample)
    return result


def replay(binary, work, cache, *checks, trace=False):
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        root = Path(tmp)
        shutil.copytree(work / "base", root / "base-0")
        (root / "CURRENT").write_text("base-0\n")
        cmd = [binary, root, str(cache), work / "update.ru", work / "queries.rq"]
        env = dict(os.environ, TRIPLELIGHT_TRACE_PLAN="1") if trace else None
        proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, timeout=1800,
                              stderr=subprocess.PIPE if trace else None, env=env)
        if proc.returncode:
            raise RuntimeError(f"{binary} exited {proc.returncode}: {proc.stderr or ''}")
        result = checked_run(proc.stdout, *checks)
        if trace:
            events = [line for line in proc.stderr.splitlines()
                      if line.startswith(("plan_trace strategy=", "column_cache ", "column_patch "))]
            if not any(line.startswith("plan_trace ") for line in events):
                raise RuntimeError("missing plan trace")
            return events
        return result


def inclusive(run):
    first, *rest = run["request"]
    return [dict(ms=first["ms"] + run["update_ms"]), *rest]


def run(args, work):
    binaries = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    nt, base = work / "input.nt", work / "base"
    generate(nt, args.subjects)
    groups = oracle(nt)[0]["pair"]
    before = answer(groups)
    build = [binaries["A"], "build", nt, base, str(args.subjects)]
    first, last = map(int, subprocess.check_output(build, text=True).split())
    if last - first + 1 != args.subjects:
        raise RuntimeError("subject IDs are not contiguous")
    # Every nonempty case edits the first anchor. Include its group in every request.
    keep = pair(offsets(first, args.subjects, 1, 1)[0])[0]
    excluded = [i * 17 % 64 for i in range(64) if i * 17 % 64 != keep][:args.requests]
    queries = [FULL] + [f"{FULL} HAVING (?k != {k})" for k in excluded]
    (work / "queries.rq").write_text("\n".join(queries) + "\n")
    boot = Path("/proc/sys/kernel/random/boot_id")
    report = dict(timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  platform=platform.platform(), boot=boot.read_text().strip() if boot.exists() else None,
                  threads=os.getenv("RAYON_NUM_THREADS"), cache_mib=args.cache_mib,
                  rounds=args.rounds, requests=args.requests, requested_pages=args.pages,
                  binary_sha256={label: sha256(path) for label, path in binaries.items()},
                  input_sha256=sha256(nt), manifest_sha256=sha256(base / "MANIFEST"),
                  subjects=args.subjects, first_subject_id=str(first), page_size=PAGE,
                  queries=queries, initial_answer=before, cases=[])
    for pages in args.pages:
        for width in ([1, CLUSTER] if pages else [0]):
            edits = offsets(first, args.subjects, pages, width)
            update, after = patch(groups, edits)
            update_file = work / "update.ru"
            update_file.write_text(update)
            checks = before, after, len(edits), excluded
            case = dict(pages=pages, page_ids=sorted({(first + i) // PAGE for i in edits}),
                        edits_per_page=width, subjects_changed=len(edits),
                        update_sha256=sha256(update_file), trials=[])
            report["cases"].append(case)
            for order in ("AB", "BA") * args.rounds:
                runs = {k: replay(binaries[k], work, args.cache_mib, *checks) for k in order}
                a, b = runs["A"], runs["B"]
                primary = compare(a["request"], b["request"])
                case["trials"].append(dict(order=order, runs=runs, queries_only=primary,
                                           including_update=compare(inclusive(a), inclusive(b))))
                print(f"{pages} pages x {width} edits {order}  "
                      f"saved {primary['cumulative_saved_ms'][-1]:.3f} ms  "
                      f"break-even {primary['break_even']}", flush=True)
                args.output.write_text(json.dumps(report, indent=2) + "\n")
            if args.trace:
                case["trace"] = {k: replay(path, work, args.cache_mib, *checks, trace=True)
                                 for k, path in binaries.items()}
                args.output.write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--subjects", type=int, default=400_000)
    parser.add_argument("--pages", type=int, nargs="+", default=[0, 1, 8, 32, 64])
    parser.add_argument("--requests", type=int, default=8)
    parser.add_argument("--rounds", type=int, default=1, help="complete ABBA sequences per case")
    parser.add_argument("--cache-mib", type=int, default=6144)
    parser.add_argument("--trace", action="store_true", help="additional untimed plan replay")
    args = parser.parse_args()
    if not 1 <= args.requests <= 63 or min(args.rounds, args.cache_mib) < 1:
        parser.error("need 1–63 requests, a positive cache size and at least one round")
    if min(args.pages) < 0 or args.subjects < max(2, max(args.pages)) * PAGE:
        parser.error("need nonnegative page counts and enough subjects for at least two pages")
    if any(k.startswith("TRIPLELIGHT_TRACE") for k in os.environ):
        parser.error("unset TRIPLELIGHT_TRACE* during timing")
    with tempfile.TemporaryDirectory() as tmp:
        run(args, Path(tmp))


if __name__ == "__main__":
    main()
