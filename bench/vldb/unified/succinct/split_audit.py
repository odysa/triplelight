"""Join the independently checked A51–A57 split ledgers by exact image identity."""

import argparse
from collections import defaultdict
from contextlib import redirect_stdout
import csv
import io
import json
from pathlib import Path
from statistics import median

import lane_meet
import lane_sweep
import lanes_panel
import local_panel
import moved_panel
import stack_panel
import vertical_panel
from evidence import RESULTS, require
from transport_panel import PROOF


def names(root):
    return {
        51: root/"moved-a51",
        52: root/"local-a52",
        53: root/"lanes-a53",
        54: root/"lane-sweep-a54",
        55: root/"lane-meet-a55",
        56: root/"vertical-a56",
        57: root/"stack-a57",
    }


def check(folders):
    def f(i):
        return folders[i]/"split.jsonl"

    with redirect_stdout(io.StringIO()):
        moved_panel.audit("split", f(51))
        local_panel.audit("split", folders[52])
        lanes_panel.audit("split", folders[53])
        lane_sweep.audit("split", f(54), folders[53])
        lane_meet.audit("split", folders[53], folders[55])
        vertical_panel.audit("split", folders[53], folders[56])
        stack_panel.audit("split", f(57), folders[56])



def tie(logs):
    a51, a52, a53, a54, a55, a56, a57 = (logs[i] for i in range(51, 58))
    seen = {}

    def equal(key, arm):
        sig = (arm["sha256"], *(int(arm[c]) for c in ("image", "payload", "navigation", "framing")))
        require(seen.setdefault(key, sig) == sig, (key, sig))

    for row in a51[1:]:
        if "build" in row:
            equal("base" if row["layout"] == "hierarchy" else "moved", row["build"])
    for row in a52[1:]:
        if "build" in row:
            equal(row["layout"], row["build"])
    for family in [a53, a55, a56]:
        for row in family:
            if "build" in row:
                equal(row["label"], row["build"])
    equal("lanes", a54[0]["build"])
    for row in a57[1:]:
        if "build" in row:
            equal("base" if row["mode"] == "base" else "planes", row["build"])
    require(set(seen) == {"base", "moved", "local", "lanes", "planes"}, seen)
    return {k: dict(sha256=v[0], bytes=v[1], payload=v[2], navigation=v[3], framing=v[4])
            for k, v in seen.items()}


def samples(logs):
    values = defaultdict(list)
    for i in (51, 52, 53, 54, 56):
        for record in logs[i]:
            if record.get("mode") != "timed":
                continue
            key = record.get("layout", record.get("label", "lanes"))
            policy = record.get("fork", record.get("lane", "both"))
            series = f"a{i}/{key}/{policy}"
            slots = {int(row["slot"]): row for row in record["rows"]}
            for slot, obs in slots.items():
                values[f"{series}/{slot}"].append(int(obs["ns"]))
            if set(PROOF).issubset(slots):
                emitted = sum(int(slots[j]["rows"]) for j in PROOF)
                require(emitted == 67_760_000, emitted)
                values[f"{series}/ten"].append(sum(int(slots[j]["ns"]) for j in PROOF))
    return dict(values)


def probes(logs, folders):
    values = defaultdict(list)
    for i in (55, 56):
        for record in logs[i]:
            if "meet" not in record:
                continue
            label, method = record["label"], record["meet"]
            path = folders[i]/f'split-{record["slot"]}.csv'
            timings = defaultdict(list)
            with path.open() as fp:
                for row in csv.DictReader(fp):
                    if int(row["cycle"]):
                        timings[row["family"]+"-"+row["op"]].append(int(row["ns"]))
            for family, ns in timings.items():
                values[f"a{i}/{label}/{method}/{family}"].append(median(ns))
    return dict(values)


def summarize(root):
    folders = names(root)
    check(folders)
    logs = {}
    for i, directory in folders.items():
        with (directory/"split.jsonl").open() as fp:
            logs[i] = list(map(json.loads, fp))
    if root.resolve() == RESULTS.resolve():
        pins = json.loads((root/"split-drivers.json").read_text())
        require(set(pins) == {str(i) for i in range(51, 58)}, pins)
        for key, records in pins.items():
            header = logs[int(key)][0]
            roles = {"builder", "driver", "sweep"}.intersection(header)
            require(set(records) == roles, (key, roles))
            for role, info in records.items():
                require(header[role] == info["sha256"] and len(bytes.fromhex(info["source"])) == 20,
                        (key, role))
                require(info["invoked"] == ((key, role) != ("52", "driver")), (key, role))
    return dict(images=tie(logs), ordered_ns=samples(logs), calls_p50_ns=probes(logs, folders))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=RESULTS)
    args = parser.parse_args()
    print(json.dumps(summarize(args.root), sort_keys=True, indent=2))
