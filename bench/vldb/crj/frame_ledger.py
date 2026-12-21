#!/usr/bin/env python3
"""Replay the local physical-access diagnostics. No performance inference."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from check_trials import inspect
from replay_campaign import check_fixture, check_logs, fixture, unpack
from trials import checksum, require

sys.path.insert(0, str(Path(__file__).resolve().parent / "reference"))
from frame_review import bundle


def observations(rows):
    """Compare semantic status and counters while ignoring timers and OS statistics."""
    return {(arm, item["id"]): (item["status"], item.get("typed"), [
        {k: v for k, v in d.items() if not k.endswith("_ns")} for d in item["batches"]])
        for arm, samples in rows.items() for item in samples}


def replay(root, tmp):
    ledger = json.loads((root / "ledger.json").read_bytes())
    old = root / "pilot.json"
    require(checksum(old) == ledger["pilot_manifest_sha256"], "historical fixture drift")
    fresh = fixture(tmp / "current", dict(split="frames"))
    sources = {True: (json.loads(old.read_bytes()), checksum(old)),
               False: (fresh, checksum(tmp / "current/manifest.json"))}
    names = {f"{name}-{mode}" for name in ("preview1", "preview32", "final1", "final32")
             for mode in ("ids", "http")} | {"mixed-ids", "continuation-ids"}
    require(names == ledger["fixtures"].keys(), "incomplete smoke ledger")
    observed, result = {}, {}
    for name, spec in ledger["fixtures"].items():
        stage, mode = name.rsplit("-", 1)
        folder = tmp / name
        unpack(root / name, folder)
        require(checksum(folder / "complete.json") == spec["receipt_sha256"], "changed receipt")
        config, rows = inspect(folder)
        require(config["mode"] == mode == spec["mode"] and config["diagnostics"]
                and config["threads"] == 1 and config["cache_mib"] == 32, "wrong mode or controls")
        require(config["memory_mib"] == (1 if stage.endswith("1") else 32), "wrong query budget")
        check_logs(folder, rows)
        check_fixture(config, rows, *sources[spec["pilot"]])
        details = observations(rows)
        require(details == observed.setdefault(stage, details), "changed answer or work across interfaces")
        status = Counter(r[0] for r in details.values())
        failed = {arm: [r["id"] for r in attempts if r["status"] != "ok"] for arm, attempts in rows.items()}
        result[name] = dict(answers=status, failed={k: v for k, v in failed.items() if v})
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("--source", type=Path)
    options = ap.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(dict(scalars=bundle(options.root / "local", options.source),
                              smoke=replay(options.root / "smoke", Path(directory))), indent=2))
