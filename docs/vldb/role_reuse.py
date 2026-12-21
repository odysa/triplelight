"""Replay the fixed G10 traversal and substitute six G11 accounting choices."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .role_costs import require
from .role_prices import HERE, digest
from .role_support import LEDGER, SNAPSHOTS, inputs, parse


PACKET = LEDGER.with_name("reuse.json")
SOURCES = [HERE / "role_support.rs", HERE / "role_reuse.rs"]
VARIANTS = ("baseline", "leader", "minimum", "raw", "joint", "epoch")
HEAD = ("mass", "forward", "reverse", "meetings", "reuse",
        "first", "decreases", "cycles", "unknown")
SEALED = "10f68eb2f6efd2c47f6cc6330949073a49701817589f814a8df5d7d22a5c28a5"


def compile_profiler(output):
    """Compile a fresh accounting module through the sealed cursor's module boundary."""
    with TemporaryDirectory() as d:
        source = Path(d) / "role_support.rs"
        source.write_bytes(SOURCES[0].read_bytes())
        source.with_name("role_support_charge.rs").write_bytes(SOURCES[1].read_bytes())
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                        source, "-o", output], check=True)


def execute(binary, path, arm, q):
    fields = [q["predicate"], int(arm == "joint")]
    for name in ("left", "right"):
        fields.append(len(q[name]))
        for pair in q[name]:
            fields.extend(pair)
    command = [binary.resolve(), path, arm]
    raw = subprocess.check_output(command, input=" ".join(map(str, fields)).encode())
    return raw.decode().splitlines()


def compare(lines, original, joint):
    jobs = {}
    for line in lines:
        mode, policy, *numbers = line.split()
        data = list(map(int, numbers))
        require(len(data) == len(HEAD) + 2*len(VARIANTS) and min(data) >= 0, "fields")
        common = dict(zip(HEAD, data[:len(HEAD)], strict=True))
        for i in range(2):
            slot = "Stream" if mode == "Marks" and i else mode
            key = slot, policy
            before = original[key]
            row = dict(common, **dict(zip(VARIANTS, data[len(HEAD)+i::2], strict=True)))
            require(all(row[k] == before[k] for k in HEAD[:5]), (key, "trace discrepancy"))
            full = before["either"]
            require(row["baseline"] == full, (key, "mismatched peak"))
            require(0 < row["leader"] <= full and
                    0 < row["epoch"] <= row["joint"] <= row["raw"] <= row["minimum"] <= full,
                    (key, "cost order"))
            if policy != "Meeting":
                require(row["minimum"] == full and not row["first"] and not row["decreases"],
                        "unexpected meeting state")
            if mode == "Raw":
                require(policy != "Meeting" or row["minimum"] <= row["leader"],
                        "all raw arrivals retain literals")
                require(row["raw"] == row["epoch"] and not row["decreases"] and not row["unknown"],
                        "raw discovery loses a mandatory arrival")
            if not joint:
                require(row["joint"] == row["raw"] and not row["unknown"], "joint-only shortcut")
            require(jobs.setdefault(key, row) == row, "unregistered stream distinction")
    require(jobs.keys() == original.keys() and len(lines) == 25, "schedule")
    return jobs


def run(binary, root):
    baseline = json.loads(LEDGER.read_bytes())["panels"]
    panels = {}
    for graph, arm, label, q, checksum, _ in inputs():
        path = root / ("l4-" + SNAPSHOTS[graph]) / "rows.bin"
        pin = baseline[label]
        require(digest(path.read_bytes()) == pin["rows_sha256"] and checksum == pin["request_sha256"],
                "unregistered graph or packet")
        print(label, file=sys.stderr, flush=True)
        lines = execute(binary, path, arm, q)
        compare(lines, parse("\n".join(pin["lines"])), arm == "joint")
        panels[label] = lines
    return dict(panels=panels, previous=SEALED,
                sources={src.name: digest(src.read_bytes()) for src in SOURCES})


def verify(result):
    require(digest(LEDGER.read_bytes()) == result["previous"] == SEALED, "different comparison")
    require(result["sources"] == {src.name: digest(src.read_bytes()) for src in SOURCES},
            "source changed")
    prior = json.loads(LEDGER.read_bytes())["panels"]
    require(result["panels"].keys() == prior.keys(), "different grid")
    stats = Counter()
    for name, lines in result["panels"].items():
        ref = parse("\n".join(prior[name]["lines"]))
        rows = compare(lines, ref, name.startswith("joint-"))
        for row in rows.values():
            stats["cases"] += 1
            for field in HEAD[5:]:
                stats[field] += row[field]
            for variant in VARIANTS[1:]:
                stats[variant] += int(row[variant] < row["baseline"])
    return stats


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(json.dumps(verify(json.loads(PACKET.read_bytes())), sort_keys=True, indent=2))
    elif sys.argv[1] == "--compile":
        compile_profiler(Path(sys.argv[2]))
    else:
        receipt = run(*map(Path, sys.argv[1:]))
        verify(receipt)
        print(json.dumps(receipt, sort_keys=True, indent=2))
