"""Check compact support profiles against certificates and prior physical GR receipts."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import subprocess

from .role_costs import require
from .role_native import POLICIES, predict
from .role_prices import DEFAULT, HERE, MODES, REGISTRY, cases, digest
from .role_retire_native import DIRECTIONS, ORDER, PAIRED, inputs


METRICS = ("mass", "pairs", "forward", "reverse", "f_starts", "r_starts",
           "reuse", "meetings", "exhausted", "saturated", "skipped", "credited",
           "final_exhaustions")
PRICES = ("base", "support", "last", "exhaust", "saturate", "either")
LEDGER = DEFAULT.with_name("support.json")
BASELINE = DEFAULT.with_name("retirement.json")
SOURCES = [HERE / name for name in ("role_support.rs", "role_support_charge.rs")]
SNAPSHOTS = {**cases(False), **cases(True)}


def run(binary, rows, joint, request):
    fields = [request["predicate"], int(joint)]
    for key in ("left", "right"):
        fields.append(len(request[key]))
        fields.extend(i for row in request[key] for i in row)
    tape = " ".join(map(str, fields)).encode()
    raw = subprocess.check_output([binary.resolve(), rows], input=tape)
    return raw.decode()


def parse(raw):
    jobs = {}
    for line in raw.splitlines():
        name, policy, *numbers = line.split()
        require(name in MODES[:5] and policy in POLICIES, "unknown job")
        values = list(map(int, numbers))
        require(len(values) == len(METRICS) + 2 * len(PRICES) and min(values) >= 0, "bad charges")
        common = dict(zip(METRICS, values[:len(METRICS)], strict=True))
        for offset in range(2):
            mode = "Stream" if offset and name == "Marks" else name
            row = dict(common, **dict(zip(PRICES, values[len(METRICS)+offset::2], strict=True)))
            if offset and mode != "Stream":
                require(row == jobs[name, policy], "inconsistent alias treatment")
            else:
                require((mode, policy) not in jobs, "duplicate job")
                jobs[mode, policy] = row
    require(jobs.keys() == set(product(ORDER, POLICIES)), "missing projection")
    return jobs


def validate(row, answer, value, peak):
    require(row["mass"] == value and row["base"] == peak, "wrong mass or baseline")
    require(answer["events"] == [row["forward"], row["reverse"]] and
            answer["starts"] == [row["f_starts"], row["r_starts"]] and
            all(row[k] == answer[k] for k in ("pairs", "meetings", "reuse")), "wrong schedule")
    require(row["credited"] <= row["skipped"] <= row["reuse"] and
            row["exhausted"] <= row["final_exhaustions"] <= row["r_starts"] and
            row["exhausted"] + row["saturated"] <= row["r_starts"], "invalid closure")
    for mid in ("exhaust", "saturate"):
        require(0 < row["either"] <= row[mid] <= row["last"] <= row["support"] <= peak,
                "invalid charge order")


def reconstruct(binary, root):
    result = {}
    for graph, arm, label, request, checksum, _ in inputs():
        source = SNAPSHOTS[graph]
        path = root / ("l4-" + source) / "rows.bin"
        anchor = digest(path.read_bytes())
        require(f"{anchor}  {source}" in (REGISTRY / "README.md").read_text().splitlines(),
                "unregistered snapshot")
        raw = run(binary, path, arm == "joint", request)
        parse(raw)
        result[label] = dict(rows_sha256=anchor, request_sha256=checksum, lines=raw.splitlines())
    return dict(panels=result, baseline=digest(BASELINE.read_bytes()),
                profiler={path.name: digest(path.read_bytes()) for path in SOURCES})


def verify(receipt):
    original = json.loads(BASELINE.read_bytes())
    require(receipt["baseline"] == digest(BASELINE.read_bytes()) and
            receipt["profiler"] == {path.name: digest(path.read_bytes()) for path in SOURCES},
            "changed physical reference or simulator")
    panels = receipt["panels"]
    observed = set()
    totals = {k: Counter() for k in POLICIES}
    for graph, _, label, request, checksum, grid in inputs():
        observed.add(label)
        source = SNAPSHOTS[graph]
        sample = panels[label]
        require(sample["request_sha256"] == checksum and
                f"{sample['rows_sha256']}  {source}" in (REGISTRY / "README.md").read_text().splitlines(),
                "changed snapshot or factor packet")
        jobs = parse("\n".join(sample["lines"]))
        for batch, policies in (("one", DIRECTIONS), ("retire", PAIRED)):
            control = original["campaigns"][batch + "/" + label]
            require(not control["budget_slots"] and control["pins"]["packet"]["sha256"] == checksum,
                    "unavailable reference")
            for (policy, mode), peak in zip(product(policies, ORDER), control["peaks"], strict=True):
                certs = grid["Marks" if mode == "Stream" else mode]
                answer = predict(policy, certs["literal" if policy == "Meeting" else "direct"])
                row = jobs[mode, policy]
                try:
                    validate(row, answer, request["positive"], peak)
                except ValueError as err:
                    raise ValueError((label, mode, policy, answer, row, peak)) from err
                stats = totals[policy]
                stats["n"] += 1
                for k in ("exhausted", "saturated", "skipped", "credited", "pairs"):
                    stats[k] += row[k]
                for lower, higher in (("support", "base"), ("last", "support"),
                                      ("exhaust", "last"), ("saturate", "last"),
                                      ("either", "exhaust"), ("either", "saturate"),
                                      ("either", "base")):
                    stats[lower + "_vs_" + higher] += row[lower] < row[higher]
    require(observed == panels.keys() and len(observed) == 26, "unexpected panels")
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", nargs=2, type=Path, metavar=("BINARY", "SOURCES"))
    options = parser.parse_args()
    if options.rebuild:
        study = reconstruct(*options.rebuild)
        verify(study)
    else:
        study = verify(json.loads(LEDGER.read_bytes()))
    print(json.dumps(study, indent=2, sort_keys=True))
