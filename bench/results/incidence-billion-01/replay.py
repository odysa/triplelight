"""Verify the portable numeric conversion records and regenerate the tables."""

import csv
from decimal import Decimal
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from feed import verify as feed

need = feed.require
read = feed.read
PINS = read(HERE / "pins.json")
EVIDENCE = PINS["evidence"]
FILES = read(HERE / "feed/graph.json")["files"]
CAL = read(HERE / "calibration.json")
SCOPES = ("smoke", "whole")
STAGES = ("encode", "compare-PSO", "compare-POS", "check", "extract")
ROLES = ("P106", "P279")
ORDERS = ("PSO", "POS")
LIMITS = ["--limits", "300000000", "3221225472", "300000000"]
ADDRESS_SPACE = 12 << 30
FIELDS = ("ordinal property rows pso_rows pos_rows observed_rows subjects objects "
          "max_subject max_object memberships_s memberships_o bytes_s bytes_o "
          "navigation_s navigation_o offset length").split()
CATALOG = ("rows", "predicates", "image", "selected", "matched")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def shape(doc, keys, why):
    need(type(doc) is dict and set(doc) == set(keys), why)


def number(n, low=0, high=2**64-1):
    need(type(n) is int and low <= n <= high, "out of range integer")
    return n


def hash_value(s, length=64):
    need(type(s) is str and re.fullmatch("[0-9a-f]{%d}" % length, s), "bad digest")


def driver(scope):
    data = (HERE / "capture.py").read_bytes()
    if scope == "smoke":
        line = b'    need(subset["sha256"]=="' + PINS[scope]["extraction"].encode() + b'","subset mismatch")\n'
        need(data.count(line) == 1, "unexpected calibration guard")
        data = data.replace(line, b"")
    need(hashlib.sha256(data).hexdigest() == PINS[scope]["driver"], "driver differs")
    return data


def sources():
    need(digest(HERE / "calibration.json") == EVIDENCE["published_calibration"], "calibration")
    base = HERE / "feed"
    need(digest(base / "SHA256SUMS") == EVIDENCE["producer"], "feed source")
    for line in (base / "SHA256SUMS").read_text("ascii").splitlines():
        h, name = line.split("  ")
        need(digest(base / name) == h, "feed file")
    for scope in SCOPES:
        driver(scope)
        need(set(PINS[scope]["streams"]) == set(ORDERS), "stream commitments")
    need(CAL["triples"] == feed.GRAPH == PINS["whole"]["rows"], "stock count")
    need(PINS["smoke"]["rows"] == sum(feed.CALIBRATE.values()), "calibration count")
    need(PINS["whole"]["extraction"] == PINS["smoke"]["extraction"], "slices differ")


def cache(scope, label, record):
    if label == "extract":
        need(record == {"state": "unknown"}, "unexpected extraction cache claim")
        return None
    shape(record, ("state", "verified", "pages"), "cache shape")
    need(record["state"] == "cold" and record["verified"] is True, "nonresident start")
    inventory = {} if label == "encode" else {"graph.seg": PINS[scope]["bytes"]}
    if label != "check":
        inventory.update((k, FILES[k]["size"]) for k in sorted(FILES))
    pages = 0
    for item, (path, size) in zip(record["pages"], inventory.items(), strict=True):
        shape(item, ("file", "pages", "resident"), "file residency")
        want = (size + 4095) // 4096
        need(item["file"] == path and number(item["pages"], 1) == want
             and number(item["resident"]) == 0, "wrong cache coverage")
        pages += want
    return pages


def predicates(records, rows, count, total):
    # The source ID becomes its sorted ordinal. Only the two published
    # properties retain a name. No dictionary IDs enter the table.
    start = seen = memberships = structure = 0
    largest = 0
    selected = {}
    for ordinal, r in enumerate(records, 1):
        shape(r, FIELDS, "predicate fields")
        need(r["ordinal"] == ordinal, "predicate order")
        for key in FIELDS:
            if key != "property":
                number(r[key])
        n = number(r["rows"], 1, 300_000_000)
        need(all(r[k] == n for k in ("pso_rows", "pos_rows", "observed_rows", "memberships_s")),
             "predicate row disagreement")
        need(1 <= r["subjects"] <= n and 1 <= r["objects"] == r["memberships_o"] <= n,
             "invalid membership count")
        for role in ("subject", "object"):
            groups, degree = r[role + "s"], r["max_" + role]
            need(groups * degree >= n and 1 <= degree <= n - groups + 1, "degree bounds")
        for side in ("s", "o"):
            public = r["bytes_" + side]
            nav = r["navigation_" + side]
            need(48 <= nav <= public - 48 and public % 8 == nav % 8 == 0, "role costs")
            structure += nav
        need(r["offset"] == start and r["length"] == 56 + r["bytes_s"] + r["bytes_o"]
             and 248 <= r["length"] <= min(3 << 30, 248 + 40*n), "frame extent")
        if r["property"]:
            name = r["property"]
            need(name in ROLES and name not in selected, "duplicate property")
            ref = CAL["relations"][ROLES.index(name)]
            need((n, r["objects"], r["max_object"]) ==
                 (ref["edges"], ref["centers"], ref["max_degree"]), "reference disagreement")
            selected[name] = {k: r[k] for k in FIELDS if k not in ("offset", "ordinal")}
        largest = max(largest, n)
        memberships += n + r["objects"]
        start += r["length"]
        seen += n
    need(len(records) == count and seen == rows and start + 32*(1+count) == total,
         "coverage mismatch")
    need(tuple(selected) == ROLES, "selected order")
    return selected, largest, memberships, structure


def stage(scope, label, record, count):
    shape(record, ("meter", "cache", "feed", "reader"), "stage fields")
    pin = PINS[scope]
    usage = record["meter"]
    shape(usage, ("arm", "elapsed_ns", "match", "processes", "scratch_sampled", "samples",
                  "scratch_end"), "usage")
    need(usage["arm"] == label, "wrong stage")
    pages = cache(scope, label, record["cache"])
    elapsed = number(usage["elapsed_ns"], 1, 2400 * 10**9)
    need(abs(elapsed - pin["wall_ms"][label] * 10**6) <= 500_000, "console time")
    for field in ("scratch_sampled", "samples", "scratch_end"):
        number(usage[field])
    need(usage["samples"] > 0, "missing scratch observations")
    compare = label.startswith("compare-")
    order = label[-3:] if compare else "PSO"
    with_feed = compare or label == "encode"
    workers = usage["processes"]
    need(len(workers) == 1 + with_feed, "missing processes")
    for i, worker in enumerate(workers):
        shape(worker, ("arm", "returncode", "rss", "user", "sys", "maj", "min", "inblk", "outblk"),
              "worker fields")
        need(number(worker["arm"]) == i and number(worker["returncode"]) == 0, "failed worker")
        need(number(worker["rss"], 1) % 1024 == 0, "peak RSS units")
        for key in ("maj", "min", "inblk", "outblk"):
            number(worker[key])
        for key in ("user", "sys"):
            need(type(worker[key]) in (int, float) and 0 <= worker[key] < 100_000, "CPU time")
    mode = "read" if compare else "build" if label == "encode" else label
    selected = mode == "extract"
    rows = PINS["smoke"]["rows"] if selected else pin["rows"]
    size = PINS["smoke"]["bytes"] - 120 if selected else 24*rows if compare else pin["bytes"]
    info = record["reader"]
    need(info["ok"] is True, "unsuccessful reader")
    for name in ("rows", "predicates", "bytes"):
        number(info[name], 1)
    number(info["elapsed_ns"], 1, elapsed)
    need(info == dict(ok=True, command=mode, order=order if compare else "-", rows=rows,
                      predicates=2 if selected else count, bytes=size, elapsed_ns=info["elapsed_ns"]),
         "reader scope")
    expected = {"bytes": 24*rows, "sha256": pin["streams"][order]} if compare else None
    need(usage["match"] == expected, "direct comparator proof")
    f = record["feed"]
    if with_feed:
        shape(f, ("order", "rows", "bytes", "predicate_count", "sha256", "sum64", "xor64",
                  "elapsed_ns", "calibration", "batches", "largest"), "feed fields")
        number(f["elapsed_ns"], 1, elapsed)
        number(f["batches"], 1)
        for key in ("rows", "bytes", "predicate_count", "largest"):
            number(f[key], 1)
        need((f["order"], f["rows"], f["bytes"], f["predicate_count"], f["sha256"]) ==
             (order, rows, 24*rows, count, pin["streams"][order]), "producer commitment")
        need(f["calibration"] == [p[order.lower() + "_sha256"] for p in CAL["relations"]],
             "independent slice digests")
        hash_value(f["sum64"], 16)
        hash_value(f["xor64"], 16)
    else:
        need(f is None, "unexpected producer")
    return [scope, label, rows, elapsed, format(Decimal(rows * 1000) / elapsed, ".6f"),
            workers[0]["rss"] if with_feed else "", workers[-1]["rss"], usage["samples"],
            usage["scratch_sampled"], usage["scratch_end"], pages if pages is not None else ""]


def table(path):
    # A million fixed-width numeric summaries is the format limit. Both
    # historical tables fit below a much smaller 4 MiB replay budget.
    with gzip.open(path, "rb") as f:
        data = f.read((4 << 20) + 1)
        need(len(data) <= 4 << 20, "predicate table too large")
    lines = csv.DictReader(io.StringIO(data.decode("ascii")), strict=True)
    need(lines.fieldnames == FIELDS, "column names")
    rows = []
    for record in lines:
        shape(record, FIELDS, "wrong column count")
        for k, v in record.items():
            if k == "property":
                need(v in ("", *ROLES), "unrecognized role")
            else:
                need(re.fullmatch("0|[1-9][0-9]*", v), "invalid decimal")
                record[k] = int(v)
        rows.append(record)
        need(len(rows) <= 1_000_000, "too many predicates")
    return rows


def write(path, rows):
    with path.open("x", newline="", encoding="ascii") as out:
        csv.writer(out, lineterminator="\n").writerows(rows)


def build(compile_info):
    shape(compile_info, ("feed", "rect", "limits", "results", "manifest_warnings",
                         "tests_passed"), "build records")
    need(compile_info["rect"] == EVIDENCE["rect"] and compile_info["feed"] ==
         EVIDENCE["feed_binary"], "original measured executables")
    need(number(compile_info["manifest_warnings"]) == 8 and
         number(compile_info["tests_passed"]) == 52, "build diagnostics")
    limits = compile_info["limits"]
    need(len(limits) == 2 and all(number(i) == ADDRESS_SPACE for i in limits),
         "address space limits")
    shape(compile_info["results"], ("build", "rect", "suite", "tests"), "compile coverage")
    for label, row in compile_info["results"].items():
        shape(row, ("exit", "stderr_bytes", "stderr_sha256"), "build status")
        need(number(row["exit"]) == 0, "failed build")
        need(number(row["stderr_bytes"]) == (4547 if label == "build" else 0),
             "unexpected diagnostic size")
        hash_value(row["stderr_sha256"])
        if label != "build":
            need(row["stderr_sha256"] == hashlib.sha256(b"").hexdigest(), "nonempty diagnostic")


def replay(root, target):
    sources()
    artifact = read(root / "receipts.json")
    shape(artifact, ("scopes", "build", "same_identity"), "input groups")
    need(artifact["same_identity"] is True, "changed boot or file identity")
    shape(artifact["scopes"], SCOPES, "both scopes required")
    build(artifact["build"])
    times = [["scope", "stage", "rows", "wall_ns", "million_rows_per_s", "producer_rss_bytes",
              "reader_or_writer_rss_bytes", "samples", "peak_scratch_bytes", "final_scratch_bytes",
              "nonresident_pages"]]
    footprints = [["scope", "layout", "rows", "predicates", "bytes", "bytes_per_triple",
                   "memberships", "navigation_bytes", "frame_headers_bytes", "directory_footer_bytes",
                   "subject_bytes", "object_bytes", "max_predicate_rows", "max_frame_bytes"]]
    matched = [["scope", "order", "rows", "compared_bytes", "sha256"]]
    keep = None
    for scope in SCOPES:
        pin = PINS[scope]
        doc = artifact["scopes"][scope]
        shape(doc, (*CATALOG, "stages", "exit"), "capture shape")
        need(number(doc["exit"]) == 0 and doc["rows"] == pin["rows"], "failed capture")
        need(doc["image"] == {"sha256": pin["image"], "bytes": pin["bytes"]}, "wrong image")
        n = number(doc["predicates"], 2, 1_000_000)
        need(n == pin["predicates"], "wrong predicate count")
        records = table(root / (scope + ".csv.gz"))
        subset, largest, memberships, nav = predicates(records, pin["rows"], n, pin["bytes"])
        size = sum(item["length"] - 24 for item in subset.values()) + 24
        need(doc["selected"] == {"sha256":pin["extraction"], "bytes":size}, "wrong subset")
        need(keep is None or keep == subset, "different selected costs")
        keep = subset
        shape(doc["stages"], STAGES, "all operations required")
        signatures = set()
        for label in STAGES:
            item = doc["stages"][label]
            times.append(stage(scope, label, item, n))
            f = item["feed"]
            if f:
                need(f["largest"] == largest, "wrong largest predicate")
                signatures.add((f["sum64"], f["xor64"]))
        need(len(signatures) == 1, "cross-order diagnostics")
        need(doc["matched"] == [[o, pin["streams"][o]] for o in ORDERS], "missing order")
        for order in ORDERS:
            matched.append([scope, order, pin["rows"], 24*pin["rows"], pin["streams"][order]])
        def footprint(name, size, costs):
            footprints.append([scope, name, pin["rows"], n, size,
                               format(Decimal(size) / pin["rows"], ".6f"), *costs])
        sides = [sum(p["bytes_" + side] for p in records) for side in ("s", "o")]
        footprint("segmented", pin["bytes"], [memberships, nav, 56*n, 32*(n+1), *sides,
                                              largest, max(p["length"] for p in records)])
        if scope == "whole":
            for name, orders in (("two-predicate-first", ("pso", "pos")),
                                 ("four-index", ("pso", "pos", "spo", "osp"))):
                footprint(name, sum(FILES[o]["size"] for o in orders), [""]*8)
    target.mkdir(mode=0o700)
    write(target / "storage.csv", footprints)
    write(target / "measurements.csv", times)
    write(target / "matches.csv", matched)


if __name__ == "__main__":
    replay(HERE / "data", Path(sys.argv[1]))
