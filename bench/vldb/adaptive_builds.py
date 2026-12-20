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


def fresh_build(records, repo, binary):
    """Reject a reused storage rlib, a different source tree or a substituted binary."""
    storage = repo / "crates/triplelight-storage/src/lib.rs"
    targets = {("triplelight_storage", "lib"): storage,
               ("triplelight", "bin"): repo / "src/bin/triplelight.rs"}
    seen = set()
    finished = False
    for row in records:
        if row["reason"] == "build-finished":
            finished = row["success"]
        if row["reason"] != "compiler-artifact":
            continue
        target = row["target"]
        key = target["name"], target["kind"][0]
        if key not in targets:
            continue
        check(key not in seen and Path(target["src_path"]).resolve() == targets[key].resolve(),
              "unexpected compiler target")
        check(row["fresh"] is False, "cached artifact in release build, use an empty Cargo target")
        if key[1] == "bin":
            check(sha256(Path(row["executable"])) == sha256(binary), "different release binary")
        seen.add(key)
    check(finished and seen == set(targets), "missing storage or executable compilation")
    return dict(binary_sha256=sha256(binary), compiled=[name for name, _ in sorted(seen)])


def rebuild(root, source, release, reference, fast, binary):
    suite, arm = reference["suite"], reference["variant"]
    share, adaptive = SWITCHES[arm]
    directory = root / suite / (arm + ("-fast" if fast else ""))
    directory.mkdir(parents=True)
    settings = SimpleNamespace(source=source, builders=1, build_memory=64,
                               interval=5, expected_triples=65537)
    report = dict(suite=suite, rows=settings.expected_triples, variant=arm, share=share,
                  adaptive=adaptive, fast_v5=fast, status="failed")
    try:
        report.update(source_sha256=sha256(source), binary_sha256=sha256(release / "triplelight"),
                      boot_sha256=hashlib.sha256(boot_id().encode()).hexdigest())
        check(reference["source_sha256"] == report["source_sha256"], "different source file")
        check(report["binary_sha256"] == binary, "release executable changed")
        with controls(share, adaptive, directory, {"TL_FAST_V5": str(fast)}):
            report.update(build(settings, directory, release, arm))
        expected = {r["order"]: r["formats"][1] for r in reference["oracle"]["comparisons"]}
        check(report["formats"] == expected, "wrong physical index version")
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
    parser.add_argument("--cargo-log", type=Path, required=True,
                        help="compiler events from a clean release build with --message-format=json")
    parser.add_argument("--reference", type=Path,
                        default=Path(__file__).resolve().parents[2] / "docs/adaptive-frames-v1/builds.jsonl")
    args = parser.parse_args()
    with args.reference.open() as stream:
        history = list(map(json.loads, stream))
    store_sizes(history)
    previous = {(r["suite"], r["variant"]): r for r in history}
    root = args.work.resolve()
    root.mkdir()
    build_info = root / "build.json"
    try:
        with args.cargo_log.open() as log:
            info = fresh_build(map(json.loads, log), Path(__file__).resolve().parents[2], args.release / "triplelight")
    except (OSError, ValueError, KeyError) as ex:
        build_info.write_text(json.dumps(dict(status="failed", error=str(ex))) + "\n")
        raise
    build_info.write_text(json.dumps(dict(status="ok", **info), indent=2) + "\n")
    failures = 0
    with (root / "rebuilds.jsonl").open("x") as stream:
        for suite in INPUTS:
            for arm in VARIANTS:
                for fast in ([0, 1] if SWITCHES[arm][1] == "off" else [0]):
                    report = rebuild(root, args.inputs / f"{suite}.nt", args.release, previous[suite, arm],
                                     fast, info["binary_sha256"])
                    print(json.dumps(report, separators=(",", ":")), file=stream, flush=True)
                    failures += report["status"] != "ok"
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
