"""Derive exact G6 alias and dynamic-record charges from SPO and certified interruptions."""

import gzip
import json
from pathlib import Path
import subprocess
import sys

from .role_costs import require
from .role_native import POLICIES, predict
from .role_prices import HERE, REGISTRY, archive, cases, digest, packet, profiles, verify


COMMON = ("forward", "reverse", "ends", "seek_calls", "intervals", "positions", "max_gap")
METERS = ("alias_reads", "suppressed", "pending", "peak_records", "visible_peak")
VARIANTS = ("Marks", "Stream")


def run(binary, path, ref, marks, joint, policies):
    ids = [x for key in ("left", "right") for x, _ in ref[key]]
    header = [ref["predicate"], str(joint).lower(), *ids]
    lines = [" ".join(map(str, header))]
    expected = {}
    for policy in policies:
        schedule = []
        certs = marks["literal" if policy == "Meeting" else "direct"]
        expected[policy] = predict(policy, certs, schedule)
        lines.append(" ".join(map(str, [policy, *schedule])))
    text = "\n".join(lines) + "\n"
    result = subprocess.check_output([binary.resolve(), path], input=text.encode()).decode()
    prices = {}
    for policy, line in zip(policies, result.splitlines(), strict=True):
        label, *fields = line.split()
        require(label == policy, "unknown policy")
        values = iter(map(int, fields))
        row = {name: next(values) for name in COMMON}
        require([row["forward"], row["reverse"]] == expected[policy]["events"],
                "unmatched depth envelope")
        for mode in VARIANTS:
            row[mode] = {name: next(values) for name in METERS}
        require(next(values, None) is None, "trailing counters")
        prices[policy] = row
    return dict(schedule_sha256=digest(text.encode()), policies=prices)


def prepare(source, binary):
    receipts = {}
    for yago in (False, True):
        for joint in (False, True):
            raw = gzip.decompress(archive(yago, joint).read_bytes())
            bundle = json.loads(raw)
            verify(bundle, yago=yago, joint=joint)
            for graph, source_name in cases(yago).items():
                path = source / f"l4-{source_name}" / "rows.bin"
                checksum = digest(path.read_bytes())
                require(f"{checksum}  {source_name}" in (REGISTRY / "README.md").read_text().splitlines(),
                        "unexpected source")
                ref, _ = packet(graph, yago)
                events = bundle["graphs"][graph]["events"]
                marks = dict(profiles(events, ref))["Marks"]
                policies = tuple(k for k in POLICIES if k != "Early" or not yago)
                receipt = run(binary, path, ref, marks, joint, policies)
                receipts.setdefault(graph, dict(rows_sha256=checksum))["joint" if joint else "role"] = receipt
    return {"profiler": digest((HERE / "role_exposure.rs").read_bytes()),
            "single": digest((HERE / "role_single.rs").read_bytes()), "panels": receipts}


if __name__ == "__main__":
    source, binary = map(Path, sys.argv[1:])
    print(json.dumps(prepare(source, binary), sort_keys=True, indent=2))
