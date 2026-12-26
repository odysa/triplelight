#!/usr/bin/env python3
"""Local release comparison. Each arm builds a fresh four-order image, verifies and drains it."""
import argparse
from collections import Counter
import os
from pathlib import Path
import re
import tempfile
import time
import traceback

import clients
from inputs import ARMS, MODES, CAPTURED, FIXTURES, POLICY, boot, clean_env, identities, save, texts
from process import build, classify, run


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite", choices=(*CAPTURED, *FIXTURES))
    p.add_argument("output", type=Path)
    for key in ["main", "candidate", "data"]:
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--head", required=True)
    p.add_argument("--arms", choices=ARMS, nargs="+", default=["main", "stratified-inline"])
    p.add_argument("--modes", choices=MODES, nargs="+", default=list(MODES))
    p.add_argument("--trials", type=int, default=2, help="Alternate arm order on each trial")
    p.add_argument("--warm", type=int, default=4, help="Even number of warm calls")
    p.add_argument("--memory", type=int, default=4096)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--timeout", type=int, default=1800, help="Seconds per native process")
    args = p.parse_args()
    if (args.warm % 2 or min(args.trials, args.warm, args.memory, args.threads, args.timeout) < 1
            or any(len(set(items)) != len(items) for items in (args.arms, args.modes))
            or not all(re.fullmatch(r"[0-9a-f]{40}", rev) for rev in (args.base, args.head))):
        p.error("positive budgets, distinct schedules and full commit hashes required")
    return args


def counts(result):
    return dict(Counter(s["status"] for calls in result["queries"].values() for s in calls))


def observe(args, config, trial, slot, arm, queries, requests, out):
    clean_env(args.threads)
    if arm in POLICY:
        os.environ["TL_PHYSICAL"] = POLICY[arm]
    stamp = boot()
    if stamp != config["host"]["boot"]:
        raise RuntimeError("boot changed")
    result = dict(boot=stamp, trial=trial, slot=slot, arm=arm, modes={}, start_ns=time.monotonic_ns())
    dest = out / "result.json"
    save(dest, result)
    release = args.main if arm == "main" else args.candidate
    with tempfile.TemporaryDirectory(dir=out) as temp:
        directory = Path(temp) / "image"
        source = args.data / (args.suite + ".nt")
        result["build"] = build(release / "triplelight", arm, source, directory, out, config)
        saved = result["build"]
        print(args.suite, trial, slot, arm, saved["status"], saved.get("bytes"), saved["ns"] / 1e9, flush=True)
        save(dest, result)
        if saved["status"] == "ok":
            # Exercise the new reader on old images. Disable every writer flag.
            result["verify"] = run([args.candidate / "triplelight", "verify", directory,
                                    "--cache-mb=256", "--scratch=" + temp], out / "verify", args.timeout)
            save(dest, result)
        for mode in args.modes:
            folder = out / mode
            folder.mkdir()
            data = dict(queries=clients.grid(config))
            if result.get("verify", {}).get("status") == "ok":
                try:
                    if mode == "http":
                        data = clients.http(release / "triplelight", directory, folder, queries, config)
                    else:
                        data = clients.embedded(release / "examples" / "embedded_bench", directory,
                                                folder, requests, mode, config)
                except Exception as e:
                    (folder / "failure.log").write_text(traceback.format_exc())
                    data["status"] = classify(str(e))
            result["modes"][mode] = data
            save(dest, result)
            print(args.suite, trial, arm, mode, counts(data), flush=True)
    result["end_ns"] = time.monotonic_ns()
    save(dest, result)


def main():
    args = parse_args()
    os.umask(0o077)
    clean_env(args.threads)
    args.output.mkdir()
    requests = args.output / "requests"
    requests.mkdir()
    queries = texts(args.suite)
    if not queries:
        raise ValueError("empty corpus")
    plan = identities(requests, args, queries)
    plan["order"] = list(queries)
    save(args.output / "plan.json", plan)
    for trial in range(args.trials):
        for slot, arm in enumerate(args.arms[::-1] if trial % 2 else args.arms):
            target = args.output / f"{trial:02d}-{slot:02d}-{arm}"
            target.mkdir()
            observe(args, plan, trial, slot, arm, queries, requests, target)


if __name__ == "__main__":
    main()
