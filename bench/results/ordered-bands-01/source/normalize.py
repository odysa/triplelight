"""Recheck a complete private capture and export five portable tables, without host or process IDs."""

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "driver"))
import panel
import receipts
import scores

TABLES = (
    "actions",
    "blocks",
    "block_losses",
    "losses",
    "keys",
    "latency",
    "key_latency",
    "ratios",
    "interaction",
    "worker_ratios",
    "routes",
    "calibration",
    "diagnostic",
    "timed",
)
SESSION = (
    "block",
    "lead",
    "api",
    "position",
    "arm",
    "exit",
    "wall_ns",
    "user_s",
    "sys_s",
    "peak_bytes",
    "calls",
    "query_ns",
    "drop_ns",
    "serial_qps",
    "worker_qps",
)
FIELDS = {
    "calls": "phase block api arm sweep position key receipt marker ns drop_ns",
    "receipts": "receipt api native_rows http media size sha256 ok",
    "markers": "marker route bridge packed group",
    "sessions": "phase " + " ".join(SESSION) + " samples_sha256 markers_sha256",
    "references": "table rows sha256",
}


def tsv(name, rows):
    stream = io.StringIO()
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow(FIELDS[name].split())
    writer.writerows(rows)
    return stream.getvalue().encode("ascii")


def response(api, ref):
    native = api == "ids"
    return (
        api,
        ref["rows"] if native else "",
        "" if native else "200",
        "" if native else "application/sparql-results+json",
        ref["body_bytes"],
        ref["body_sha256"],
        "1",
    )


def dictionary(lookup):
    return [(i, *parts) for parts, i in lookup.items()]


def counters(lines):
    """Keep numeric counter order. The acquisition gate has already checked all labels."""
    bridge = ",".join(lines[0].split()[3:])
    packed = group = ""
    route = None
    for line in lines[1:]:
        tag, kind, *fields = line.split()
        counts = ",".join(item.split("=")[1] for item in fields)
        if tag == "ORDERED223":
            packed = counts
        else:
            assert tag == "GROUP253"
            group, route = counts, kind
    assert route
    return route, bridge, packed, group


def records(run, refs, phases):
    """Accept only fully checked phases in dispatch order. Copy only the declared public fields."""
    calls, sessions = [], []
    bodies, markers = {}, {}
    for phase, (history, workers) in phases.items():
        cursor = iter(history)
        for worker in workers:
            trace = []
            for _ in range(worker["calls"]):
                item = next(cursor)
                assert item["tag"] == worker["tag"]
                api, key = item["api"], item["key"]
                fields = response(api, refs[key])
                receipt = bodies.setdefault(fields, len(bodies))
                marker = ""
                lines = json.loads(item["markers"])
                if phase == "diagnostic":
                    trace.extend(lines)
                    marker = markers.setdefault(counters(lines), len(markers))
                else:
                    assert phase == "timed" and lines == []
                calls.append(
                    (
                        phase,
                        item["block"],
                        api,
                        item["arm"],
                        item["sweep"],
                        item["case_position"],
                        key,
                        receipt,
                        marker,
                        item["ns"],
                        item["drop_ns"],
                    )
                )
            path = run / phase / worker["tag"] / "samples.jsonl"
            marker_bytes = "".join(line + "\n" for line in trace).encode("ascii")
            sessions.append(
                (
                    phase,
                    *(worker[k] for k in SESSION),
                    panel.sha(path),
                    panel.digest(marker_bytes),
                )
            )
        assert next(cursor, None) is None
    return dict(
        calls=calls,
        receipts=dictionary(bodies),
        markers=dictionary(markers),
        sessions=sessions,
    )


class TableHash:
    """Feed the same TSV bytes to SHA-256 as the private report, without keeping a second copy."""

    def __init__(self):
        self.state = hashlib.sha256()

    def write(self, value):
        self.state.update(value.encode("ascii"))


def references(phases):
    tables, _ = scores.reduce(*phases["timed"])
    tables["routes"] = receipts.routes(phases["diagnostic"][0])
    tables.update(diagnostic=phases["diagnostic"][0], timed=phases["timed"][0])
    assert set(tables) == set(TABLES)
    for name in TABLES:
        sink = TableHash()
        header = {"losses": "actions", "block_losses": "blocks"}.get(name, name)
        receipts.stream_table(sink, tables[name], tables[header][0])
        yield name, len(tables[name]), sink.state.hexdigest()


def capture(run, binding):
    phases = {
        "diagnostic": receipts.phase(run, binding, True),
        "timed": receipts.phase(run, binding, False),
    }
    result = records(run, panel.cases(run), phases)
    result["references"] = references(phases)
    return {f"{k}.tsv": tsv(k, v) for k, v in result.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path, help="same admitted capture as driver/receipts.py grade")
    p.add_argument("out", type=Path, help="new output directory")
    args = p.parse_args()
    root = args.run.resolve(strict=True)
    binding = receipts.plan(root, os.environ["BAND_PLAN"])
    files = capture(root, binding)
    args.out.mkdir()
    for name, body in files.items():
        with (args.out / name).open("xb") as stream:
            stream.write(body)
    with (args.out / "SHA256SUMS").open("x", encoding="ascii") as stream:
        for name in sorted(files):
            print(panel.digest(files[name]), name, sep="  ", file=stream)
    print(panel.sha(args.out / "SHA256SUMS"))


if __name__ == "__main__":
    main()
