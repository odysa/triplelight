#!/usr/bin/env python3
"""Register an ordered series of already packed schedules for public replay."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil

from audit import check, decode, read, require
from inputs import sha
from report import campaign, settings


def add(root, label, purpose, paths, control, *, eight=False):
    require(re.fullmatch("[a-z0-9-]+", label), "panel name")
    folder = root / label
    manifest = root / "campaign.json"
    obj = decode(manifest.read_bytes()) if manifest.exists() else {"panels": {}}
    require(label not in obj["panels"] and not folder.exists(), "duplicate panel")
    require((purpose == "timing") == bool(control), "choose a control for every timing panel")
    ordered = sorted(((read(path), path) for path in paths), key=lambda x: x[0]["records"][0]["start_ns"])
    item = dict(purpose=purpose, control=control, cases={})
    counts = Counter()
    files = {}
    for data, path in ordered:
        check(data)
        p = data["plan"]
        for key in ("main", "host"):
            require(obj.setdefault(key, p[key]) == p[key], "boot or control changed")
        schedule = settings(p)
        require(item.setdefault("settings", schedule) == schedule, "mixed schedules")
        require(item.setdefault("candidate", p["candidate"]) == p["candidate"], "candidate changed")
        suite = p["suite"]
        require(suite not in files and path.is_file(), "unique suite receipt")
        item["cases"][suite] = dict(sha256=sha(path), arms=p["arms"])
        files[suite] = path
        counts.update(c["status"] for start in data["records"] for m in start["modes"].values()
                      for calls in m["queries"].values() for c in calls)
    item["outcomes"] = dict(counts)
    obj["panels"][label] = item
    pending = {f"{label}/{suite}.json.gz": path for suite, path in files.items()}
    totals, tables = campaign(root, eight=[label] if eight else [], manifest=obj, pending=pending)
    folder.mkdir(parents=True)
    for suite, path in files.items():
        shutil.copyfile(path, folder / (suite + ".json.gz"))
    # Panel and case insertion order is the declared schedule.
    manifest.write_text(json.dumps(obj, indent=2) + "\n")
    for name, body in tables.items():
        (root / name).write_text(body)
    print(label, totals[label])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("label")
    cli.add_argument("purpose", choices=["pilot", "qualification", "timing"])
    cli.add_argument("inputs", type=Path, nargs="+")
    cli.add_argument("--control")
    cli.add_argument("--eight", action="store_true",
                     help="require all eight pinned inputs and exact historical Jena references")
    args = cli.parse_args()
    add(args.root, args.label, args.purpose, args.inputs, args.control, eight=args.eight)
