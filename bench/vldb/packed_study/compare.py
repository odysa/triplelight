#!/usr/bin/env python3
"""Measure a fresh main and an opt-in revision on one disposable Linux fixture."""
import argparse
from hashlib import sha256 as digest
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import time

from catalog import catalog, packed_tail
import plan
from plan import FRAME_WINDOWS, ITEMS, LIMITS, SOURCE, STORES, TRIPLES
import layout_trials as layout
from layout_trials import require
from run_queries import canonical
from storage import boot_id, sha256, store_files


def identities(releases):
    return {label: {exe: sha256(root / exe) for exe in layout.EXECUTABLES}
            for label, root in releases.items()}


def setup(releases, commits, texts):
    binaries = identities(releases)
    require(all(re.fullmatch("[a-f0-9]{40}", sha) for sha in commits.values())
            and len(set(commits.values())) == 2, "invalid or duplicate commits")
    require(all(binaries["main"][exe] != binaries["candidate"][exe]
                for exe in layout.EXECUTABLES), "identical executables")
    return dict(commits=commits, binaries=binaries, boot=boot_id(),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                kernel=platform.release(), host=platform.machine(), limits=LIMITS,
                rayon_threads=int(os.environ["RAYON_NUM_THREADS"]), stats=False,
                source_sha256=SOURCE, triples=TRIPLES,
                query_sha256={name: digest(text.encode()).hexdigest() for name, text in texts.items()})


def build_stores(args, manifest, releases, emit):
    ledger, stores = {}, {}
    for ordinal, arm in enumerate(manifest["builds"]):
        require(boot_id() == manifest["boot"], "boot changed during ingestion")
        print("build", ordinal, arm, flush=True)
        root = args.work / str(ordinal)
        root.mkdir()
        _, share, encoding = layout.NAMES[arm]
        release = releases["main" if arm == "main" else "candidate"]
        with layout.controls(share, encoding, root, layout.settings(arm)["build"]):
            row = layout.build(args, root, release, arm)
        fences = {}
        for key in layout.FILES[2:]:
            with (root / "db" / key).open("rb") as stream:
                stream.seek(-32, os.SEEK_END)
                fences[key] = stream.read().hex()
        emit(dict(kind="build", ordinal=ordinal, arm=arm, identities=fences, **row))
        require(row["formats"] == layout.formats(arm), "wrong layout")
        layout.parity(ledger, arm, row["files"])
        stores.setdefault(arm, root / "db")
    return ledger, stores


def trace(args, release, text, expected):
    """Run a separate untimed embedded probe, keeping only packed diagnostics."""
    cmd = [release / "wdbench-ids", args.store, str(args.cache_mb), str(args.timeout),
           str(args.memory_mb), str(args.max_rows), str(args.max_bytes)]
    result = subprocess.run(cmd, input=(text + "\n").encode(), check=True, capture_output=True,
                            timeout=args.startup_timeout + args.timeout + args.grace)
    ready, status, body = result.stdout.split(b"\n", 2)
    require(ready == f"ready {TRIPLES}".encode(), "wrong graph size during trace")
    state, _, rows, size = status.split()
    require(state == b"ok" and int(rows) == expected[0] and len(body) == int(size)
            and canonical(body, "ORDER BY" in text) == expected, "diagnostic answer mismatch")
    return [line for line in result.stderr.decode().splitlines() if line.startswith("packed_")]


def run_queries(args, manifest, releases, stores, texts, answers, emit, protocol, diagnostic):
    failures = 0
    previous = None
    traces = {}
    for ordinal, tag in enumerate(protocol.sessions()):
        require(boot_id() == manifest["boot"], "boot changed during queries")
        arm, query = tag["arm"], tag["query"]
        if (query, tag["mode"]) != previous:
            previous = query, tag["mode"]
            print("query", ordinal, tag["panel"], *previous, flush=True)
        # The two query interfaces receive exactly the same single-line text.
        text = texts[query]
        name, policy = protocol.POLICIES[arm]
        release = releases["main" if arm == "main" else "candidate"]
        attempted = 0

        def record(row):
            nonlocal attempted, failures
            attempted += 1
            failures += row["status"] != "ok"
            emit(row)

        try:
            with layout.controls("off", "off", args.work, policy):
                layout.drain(args, release, stores[name], tag["mode"], text,
                             dict(kind="query", ordinal=ordinal, **tag), answers, record,
                             evict_pages=manifest.get("evict", True))
        except Exception as error:
            failures += 1
            emit(dict(kind="error", ordinal=ordinal, **tag, exception=type(error).__name__))
        if attempted != args.runs + 1:
            failures += 1
            emit(dict(kind="incomplete", ordinal=ordinal, **tag, attempted=attempted))
        if policy:
            traces[arm, query] = (name, policy, release, text)

    for (arm, query), (name, policy, release, text) in traces.items():
        require(boot_id() == manifest["boot"], "boot changed during diagnostics")
        args.store = stores[name]
        try:
            with layout.controls("off", "off", args.work, {**policy, "TL_PACKED_TRACE": "1"}):
                if diagnostic is None:
                    events = trace(args, release, text, answers[query])
                    emit(dict(kind="trace", arm=arm, query=query, events=events))
                else:
                    diagnostic(args, release, query, arm, texts, answers, emit)
        except Exception as error:
            failures += 1
            emit(dict(kind="trace_error", arm=arm, query=query, exception=type(error).__name__))
    return failures


def compare(args, protocol=plan, diagnostic=None):
    args.output.mkdir()
    args.work.mkdir()
    args.expected_triples = TRIPLES
    packed_tail.prepare(args.work / "fixture", ITEMS, True)
    args.source = args.work / "fixture/input.nt"
    source, triples, texts, answers = catalog(ITEMS, True, getattr(protocol, "extra", None))
    require((sha256(args.source), source, triples) == (SOURCE, SOURCE, TRIPLES), "fixture changed")
    texts = {name: " ".join(text.splitlines()) for name, text in texts.items()}
    releases = {"main": args.main, "candidate": args.candidate}
    commits = {"main": args.main_sha, "candidate": args.candidate_sha}
    manifest = setup(releases, commits, texts)
    manifest.update(version=protocol.VERSION, frame_windows=FRAME_WINDOWS, builds=list(STORES + STORES[::-1]),
                    policies=protocol.POLICIES)
    if hasattr(args, "evict"):
        manifest.update(evict=args.evict, system=platform.system())
    (args.output / "setup.json").write_text(json.dumps(manifest, indent=2) + "\n")
    with (args.output / "samples.jsonl").open("x") as log:
        def emit(row):
            print(json.dumps(row, separators=(",", ":")), file=log, flush=True)

        ledger, stores = build_stores(args, manifest, releases, emit)
        failures = run_queries(args, manifest, releases, stores, texts, answers, emit, protocol, diagnostic)
    checks = layout.verify_samples(stores, FRAME_WINDOWS)
    (args.output / "frames.json").write_text(json.dumps(checks, indent=2) + "\n")
    for arm, path in stores.items():
        require(store_files(path, 4) == ledger[arm], "snapshot changed during queries")
    require(boot_id() == manifest["boot"], "boot changed")
    require(sha256(args.source) == SOURCE and identities(releases) == manifest["binaries"],
            "source or executable changed")
    require(not failures, f"{failures} failed or incomplete events")
    checksums = {p.name: sha256(p) for p in args.output.iterdir()}
    (args.output / "complete.json").write_text(json.dumps(checksums, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("main", "candidate", "work", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("main_sha")
    parser.add_argument("candidate_sha")
    parser.set_defaults(**LIMITS)
    compare(parser.parse_args())
