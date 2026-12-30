"""Replay matched numeric build and all-order results from anonymized producer receipts."""

import csv
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
PIN = "939ba38502263b3dc27c1fe8a0458e4d568b482e505ebadbf4d1ca1d39e3be67"
N = 100_000_000
BUILDS = ("dual-stars", "dual-rank8", "dual-intern", "source", "dual-ranked", "dual-rank11", "dual-split")
MODES = ("winner", "direct", "legacy", "radix")
ORDERS = ("SPO", "PSO", "POS", "OSP", "SOP", "OPS")
BUILD_FIELDS = "read_ns construct_ns write_sync_ns total_ns".split()
SCAN_FIELDS = "open_ns scan_ns aligned runs max_fibers pushes moves bypass peak_cursors".split()
COUNTERS = "wall_ns max_rss_bytes temporary_peak_sampled_bytes temporary_samples minor_faults major_faults in_blocks out_blocks".split()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def anchors():
    payload = (HERE / "anchors.json").read_bytes()
    require(digest(payload) == PIN, "historical metadata")
    return json.loads(payload)


def builds():
    for state, methods in (("cold", BUILDS), ("warm", BUILDS[::-1])):
        for method in methods:
            yield state, method


def orders():
    for i, order in enumerate(ORDERS):
        k = i % 4
        yield order, MODES[k:] + MODES[:k]


def schedule():
    for i, (state, method) in enumerate(builds()):
        yield f"build{i:02}", "build", method, state, "", "image04"
    for order, modes in orders():
        first = f"{order}-{modes[0]}"
        for m in modes:
            job = order + "-" + m
            yield job, "export", m, "warm", order, order + "-ref" if job == first else first
            if job == first:
                yield order + "-ref", "reference", m, "warm", order, "raw"


def write(folder, tables):
    folder.mkdir()
    for name, rows in tables.items():
        with (folder / (name + ".csv")).open("x", encoding="ascii", newline="") as f:
            w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
            w.writeheader()
            for row in rows:
                require(
                    row.keys() == rows[0].keys()
                    and all(re.fullmatch(r"[-a-zA-Z0-9.,_]*", str(v)) for v in row.values()),
                    "non-portable fields",
                )
                w.writerow(row)


def load(path):
    with path.open(encoding="ascii", newline="") as f:
        reader = csv.DictReader(f)
        require(len(set(reader.fieldnames)) == len(reader.fieldnames), "duplicate field")
        result = []
        for row in reader:
            require(None not in row and None not in row.values(), "column count")
            result.append({k: int(v) if v.isdigit() and len(v) < 32 else v for k, v in row.items()})
        return result


def validate(rows):
    pins = anchors()
    images = pins["image_fields"]
    require(
        images["headers"] + images["navigation"] + images["incidence"] == pins["image"]["bytes"]
        and images["rows"] == N,
        "inventory",
    )
    seen = set()
    builds_by_key = {}
    scans = {}
    for row, job in zip(rows, schedule(), strict=True):
        name, role, mode, state, order, witness = job
        require(
            tuple(row[k] for k in ("trial", "role", "mode", "cache", "order", "witness")) == job,
            "schedule or verification chain",
        )
        require(
            row["status"] == "ok" and row["exit_code"] == row["stderr_bytes"] == 0, "process or verdict"
        )
        require(row["rows"] == N and row["same"] == 1, name)
        for field in ("receipt", "stdout_sha256"):
            require(re.fullmatch("[a-f0-9]{64}", row[field]), field)
        require(row["receipt"] not in seen, "duplicate receipt")
        seen.add(row["receipt"])
        wall = row["wall_ns"]
        require(
            row["timeout_s"] == (900 if role == "build" else 480) and 0 < wall < row["timeout_s"] * 10**9,
            name + " clock",
        )
        require(
            min(row[k] for k in COUNTERS) >= 0
            and min(row["temporary_samples"], row["max_rss_bytes"]) > 0,
            name + " resources",
        )
        for k in ("user_s", "system_s"):
            v = Decimal(row[k])
            require(v.is_finite() and v >= 0, k)
        size = row["page_bytes"]
        require(size >= 4096 and size & (size - 1) == 0, "page size")
        pages = ((pins["image"]["bytes"] if role == "export" else 24 * N) + size - 1) // size
        secondary = (24 * N + size - 1) // size if role == "reference" else 0
        require(
            1 <= row["attempts"] <= 4
            and (row["pages"], row["resident"], row["extra_pages"], row["extra_resident"])
            == (pages, 0 if state == "cold" else pages, secondary, secondary),
            "cache state",
        )
        target = pins["image"] if role == "build" else dict(bytes=24 * N, sha256=pins["orders"][order])
        require(
            (row["bytes"], row["candidate_sha256"]) == (target["bytes"], target["sha256"]),
            "candidate digest",
        )
        if role == "build":
            phases = [row[k] for k in BUILD_FIELDS[:-1]]
            require(
                min(phases) > 0
                and sum(phases) == row["total_ns"] <= wall
                and all(row[k] == "" for k in SCAN_FIELDS),
                "construction timing",
            )
            builds_by_key[state, mode] = row
        elif role == "export":
            require(
                row["aligned"] == int(mode != "legacy") and all(row[k] == "" for k in BUILD_FIELDS),
                "activation",
            )
            require(
                min(row["scan_ns"], row["open_ns"]) > 0 and row["scan_ns"] + row["open_ns"] <= wall,
                "export timing",
            )
            require(0 < row["max_fibers"] <= row["runs"] <= N, "span counts")
            queue = order[0] != "P" and mode != "legacy"
            require(
                row["peak_cursors"] == (7777 if queue else int(mode != "legacy")), "predicate cursors"
            )
            for key, nonzero in (
                ("pushes", queue),
                ("moves", queue and mode != "direct"),
                ("bypass", queue and mode == "winner"),
            ):
                require(row[key] >= 0 and (row[key] > 0) == nonzero, key)
            scans[order, mode] = row
        else:
            require(all(row[k] == "" for k in BUILD_FIELDS + SCAN_FIELDS), "comparator metrics")
            first, last = [tuple(map(int, row[k].split(","))) for k in ("first", "last")]
            require(len(first) == len(last) == 3 and first < last, "reference endpoints")
    for order in ORDERS:
        w = scans[order, "winner"]
        require(
            w["pushes"] + w["bypass"]
            == scans[order, "radix"]["pushes"]
            == scans[order, "direct"]["pushes"],
            "queue accounting",
        )
        require(
            len({(scans[order, m]["runs"], scans[order, m]["max_fibers"]) for m in MODES}) == 1,
            "run accounting",
        )
    return builds_by_key, scans


def ratio(a, b):
    return f"{Decimal(a) / Decimal(b):.6f}"


def seconds(ns):
    return f"{Decimal(ns) / 10**9:.9f}"


def construction(build):
    output = []
    for (state, mode), row in build.items():
        src = build[state, "source"]
        base = build[state, "dual-stars"]
        wall = row["wall_ns"]
        output.append(
            dict(
                cache=state,
                mode=mode,
                wall_s=seconds(wall),
                Mtriple_s=ratio(N * 1000, wall),
                through_sync_s=seconds(row["total_ns"]),
                peak_rss_bytes=row["max_rss_bytes"],
                sampled_scratch_bytes=row["temporary_peak_sampled_bytes"],
                wall_ratio_source=ratio(wall, src["wall_ns"]),
                rss_ratio_source=ratio(row["max_rss_bytes"], src["max_rss_bytes"]),
                wall_ratio_stars=ratio(wall, base["wall_ns"]),
                wall_ratio_split=ratio(wall, build[state, "dual-split"]["wall_ns"]),
                wall_ratio_rank8=ratio(wall, build[state, "dual-rank8"]["wall_ns"]),
                wall_ratio_rank11=ratio(wall, build[state, "dual-rank11"]["wall_ns"]),
            )
        )
    return output


def compare(scans, orders, method, baseline):
    result = {}
    for key in ("wall", "scan"):
        pairs = [(scans[o, method][key + "_ns"], scans[o, baseline][key + "_ns"]) for o in orders]
        elapsed = sum(x for x, _ in pairs)
        control = sum(y for _, y in pairs)
        result[key + "_s"] = seconds(elapsed)
        result[key + "_baseline_s"] = seconds(control)
        result[key + "_ratio"] = ratio(elapsed, control)
        result[key + "_median_ratio"] = ratio(median(Decimal(x) / y for x, y in pairs), 1)
        result[key + "_wins"] = sum(x < y for x, y in pairs)
    return result


def summarize(rows):
    build, scans = validate(rows)
    exports = []
    for (order, method), r in scans.items():
        wall = r["wall_ns"]
        scan = r["scan_ns"]
        exports.append(
            dict(
                order=order,
                method=method,
                wall_s=seconds(wall),
                open_s=seconds(r["open_ns"]),
                scan_s=seconds(scan),
                remaining_s=seconds(wall - scan - r["open_ns"]),
                wall_Mtriple_s=ratio(N * 1000, wall),
                peak_rss_bytes=r["max_rss_bytes"],
                sampled_scratch_bytes=r["temporary_peak_sampled_bytes"],
                wall_ratio_legacy=ratio(wall, scans[order, "legacy"]["wall_ns"]),
                scan_ratio_legacy=ratio(scan, scans[order, "legacy"]["scan_ns"]),
                wall_ratio_radix=ratio(wall, scans[order, "radix"]["wall_ns"]),
                scan_ratio_radix=ratio(scan, scans[order, "radix"]["scan_ns"]),
                pushes=r["pushes"],
                moves=r["moves"],
                bypass=r["bypass"],
            )
        )
    contrasts = []
    for group, orders_ in (
        ("all", ORDERS),
        ("merge", ("SPO", "OSP", "SOP", "OPS")),
        ("predicate_first", ("PSO", "POS")),
    ):
        for method, base in (
            ("direct", "legacy"),
            ("radix", "direct"),
            ("winner", "radix"),
            ("winner", "legacy"),
        ):
            contrasts.append(
                dict(
                    group=group,
                    n=len(orders_),
                    method=method,
                    baseline=base,
                    **compare(scans, orders_, method, base),
                    pushes=sum(scans[o, method]["pushes"] for o in orders_),
                    moves=sum(scans[o, method]["moves"] for o in orders_),
                    bypass=sum(scans[o, method]["bypass"] for o in orders_),
                )
            )
    return dict(construction=construction(build), exports=exports, matched=contrasts)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: study.py NEW_OUTPUT_DIRECTORY")
    path = HERE / "data/runs.csv"
    require(
        digest(path.read_bytes()) + "  data/runs.csv" in (HERE / "SHA256SUMS").read_text().splitlines(),
        "input checksum",
    )
    write(Path(sys.argv[1]), summarize(load(path)))
