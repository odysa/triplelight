#!/usr/bin/env python3
"""Rebuild the adaptive small-store panel and retain failures beside the outputs."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from adaptive_report import INPUTS, SWITCHES, VARIANTS, store_sizes
from layout_trials import build, controls
from storage import boot_id, sha256
from verify_frames import check


def rebuild(root, source, release, reference):
    suite, arm = reference["suite"], reference["variant"]
    share, adaptive = SWITCHES[arm]
    directory = root / suite / arm
    directory.mkdir(parents=True)
    settings = SimpleNamespace(source=source, builders=1, build_memory=64,
                               interval=5, expected_triples=65537)
    report = dict(suite=suite, rows=settings.expected_triples, variant=arm, share=share,
                  adaptive=adaptive, status="failed")
    try:
        report.update(source_sha256=sha256(source), binary_sha256=sha256(release / "triplelight"),
                      boot_sha256=hashlib.sha256(boot_id().encode()).hexdigest())
        check(reference["source_sha256"] == report["source_sha256"], "different source file")
        with controls(share, adaptive, directory):
            report.update(build(settings, directory, release, arm))
        verifier = Path(__file__).with_name("verify_frames.py")
        process = subprocess.run([sys.executable, verifier, root / suite / "v5/db", directory / "db"],
                                 capture_output=True, text=True)
        check(process.returncode == 0, process.stderr + process.stdout)
        report["oracle"] = json.loads(process.stdout)
        check(reference["files"] == report["files"], "different stored bytes")
        check(reference["oracle"] == report["oracle"], "different comparison receipt")
        report["status"] = "ok"
    except Exception as error:
        report["error"] = repr(error)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="directory containing the triplelight executable")
    parser.add_argument("inputs", type=Path, help="directory containing the four .nt files")
    parser.add_argument("work", type=Path, help="new output directory")
    parser.add_argument("--reference", type=Path,
                        default=Path(__file__).resolve().parents[2] / "docs/adaptive-frames-v1/builds.jsonl")
    args = parser.parse_args()
    with args.reference.open() as stream:
        history = list(map(json.loads, stream))
    store_sizes(history)
    previous = {(r["suite"], r["variant"]): r for r in history}
    root = args.work.resolve()
    root.mkdir()
    failures = 0
    with (root / "rebuilds.jsonl").open("x") as stream:
        for suite in INPUTS:
            for arm in VARIANTS:
                report = rebuild(root, args.inputs / f"{suite}.nt", args.release, previous[suite, arm])
                print(json.dumps(report, separators=(",", ":")), file=stream, flush=True)
                failures += report["status"] != "ok"
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
