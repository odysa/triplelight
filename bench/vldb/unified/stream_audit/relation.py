"""Match persisted images, complete ordered scans, all selective reads and the grammar refusal."""

from .archive import require
from .reference import keys, logical
from .run import N, PAGE, counters, same, text


SECTIONS = ("framing", "navigation", "payload", "replicas")
SCAN = """order batch rows hash ns file_bytes file_reads file_seeks file_read_bytes storage_bytes
upper_bytes directory_calls directory_bytes window_reads window_bytes parts_opened reopened repeat_bytes
ranges staged direct pushes peak_heads peak_pending_rows peak_queue_bytes local_read_bytes decoded
buffered sorted""".split()
SELECT = """order sample rows hash ns bytes reads seeks directory images leaves decoded local_read_bytes
buffered sorted peak_heads peak_pending_rows peak_queue_bytes""".split()
BUILD = """rows checked input_bytes buffer limit factor scratch_bytes image_bytes parts build_ns write_ns
build_write_ns verify_ns directory_bytes window_bytes windows framing payload navigation replicas
read_bytes decoded buffered sorted""".split()


def footprint(size, fields, total):
    sections = {key: fields[key] for key in SECTIONS}
    require(sum(sections.values()) == total == size, "image accounting")
    return dict(total=size, **sections)


def build(files, journal, arm):
    name = f"{arm}/build"
    clock = journal["processes"][name]["wall_ns"]
    image = journal["images"][arm]
    row = text(files[f"extra/{name}/stdout"])
    require(set(row) == {*BUILD, "mode", "magic"}, "strip header")
    counters(row, BUILD)
    require(
        row["mode"] == arm
        and row["magic"] == "TLGRID01"
        and row["buffer"] == 65_536
        and row["factor"] == row["write_ns"] == 0
        and row["limit"] == 256
        and row["windows"] == (N + 255) // 256,
        "strip parameters",
    )
    require(
        row["rows"] == row["checked"] == row["decoded"] == N
        and row["input_bytes"] == N * 24
        and row["scratch_bytes"] == image["scratch"] == 0,
        "strip source or spill",
    )
    require(
        row["directory_bytes"] + row["window_bytes"] == row["image_bytes"],
        "strip directory",
    )
    footprint(image["image"]["bytes"], row, row["image_bytes"])
    require(
        0 < row["build_ns"] <= row["build_write_ns"]
        and 0 < row["verify_ns"] <= clock - row["build_write_ns"],
        "strip phase clocks",
    )
    return row


def full_scan(row, p, built, reference, order):
    require(set(row) == set(SCAN), "scan fields")
    counters(row, SCAN)
    require((row["order"], row["batch"]) == (order, 256), "wrong order or batch")
    require((row["rows"], row["hash"]) == reference[order], "complete sorted answer")
    require(row["decoded"] == row["direct"] + row["staged"] == N, "scan rows")
    require(
        row["window_reads"] == row["ranges"] == built["windows"]
        and row["parts_opened"] == built["parts"]
        and row["reopened"] == row["repeat_bytes"] == 0,
        "scan windows",
    )
    require(
        row["window_bytes"] == built["window_bytes"]
        and row["directory_bytes"] == built["directory_bytes"]
        and row["file_reads"]
        == row["file_seeks"]
        == row["window_reads"] + row["directory_calls"]
        and row["file_bytes"]
        == row["file_read_bytes"]
        == row["upper_bytes"]
        == built["image_bytes"],
        "whole file coverage",
    )
    require(
        0 < row["ns"] <= p["wall_ns"]
        and row["storage_bytes"] == p["cold_pages"] * PAGE == 512 * p["in_blocks"],
        "scan process",
    )
    return row


def samples(raw, p, size, gold):
    records = [text(line) for line in raw.splitlines()]
    roster = [key for i in range(6) for key in keys(i)]
    require(len(records) == len(roster) == 120, "selective coverage")
    for item, key in zip(records, roster, strict=True):
        require(set(item) == {*SELECT, "kind"}, "selective fields")
        counters(item, SELECT)
        require(logical(item, key) == gold[key], "selective answer")
        require(
            item["decoded"] >= item["rows"]
            and item["ns"] > 0
            and item["leaves"] <= item["seeks"] == item["reads"]
            and 0 < item["bytes"] == item["directory"] + item["images"] <= size,
            "selective charges",
        )
    totals = {
        k: sum(r[k] for r in records)
        for k in ("rows", "bytes", "reads", "decoded", "ns")
    }
    require(totals["ns"] <= p["wall_ns"], "selective clocks")
    return dict(
        totals, requests=len(records), largest_bytes=max(r["bytes"] for r in records)
    )


def strip(files, journal, arm, full, small):
    compiled = build(files, journal, arm)
    clocks = journal["processes"]
    scans = []
    for order in range(6):
        name = f"{arm}/disk-{order}"
        line = text(files[f"extra/{name}/stdout"])
        scans.append(full_scan(line, clocks[name], compiled, full, order))
    probes = samples(
        files[f"extra/{arm}/peek/stdout"],
        clocks[f"{arm}/peek"],
        compiled["image_bytes"],
        small,
    )
    main = clocks[f"{arm}/build"]
    complete = [clocks[f"{arm}/disk-{k}"] for k in range(6)]
    return dict(
        construction=compiled,
        scan_count=len(scans),
        scan_bytes=sum(r["file_read_bytes"] for r in scans),
        scan_wall_ns=sum(p["wall_ns"] for p in complete),
        scan_rss_bytes=max(p["max_rss_bytes"] for p in complete),
        scan_peak_queue_bytes=max(r["peak_queue_bytes"] for r in scans),
        scan_peak_pending_rows=max(r["peak_pending_rows"] for r in scans),
        build_rss_bytes=main["max_rss_bytes"],
        build_wall_ns=main["wall_ns"],
        order_ns=[r["ns"] for r in scans],
        prefix=probes,
    )


def fields(raw):
    out = {}
    for literal in raw.split():
        key, value = literal.split("=", 1)
        require(
            key not in out and value.isascii() and value.isdecimal(), "grammar counter"
        )
        out[key] = int(value)
    counters(out, out)
    return out


def grammar(files, journal):
    clocks = journal["processes"]
    source = journal["images"]["pages"]
    built = fields(files["extra/pages/build/stdout"])
    sections = footprint(source["image"]["bytes"], built, built["bytes"])
    build_job, failed, point = (
        clocks["pages/" + name] for name in ("build", "smaller", "point")
    )
    require(
        built["rows"] == built["source"] == N
        and built["runs"] > 0
        and built["spill"] == source["scratch"]
        and 0 < built["build_ns"] + built["write_ns"] <= build_job["wall_ns"],
        "grammar build",
    )
    refusal = fields(files["extra/pages/smaller/stdout"])
    signals = {
        family + "_" + counter: 0
        for family in ("image", "slots", "heads", "links")
        for counter in ("refs", "lines", "32k", "2m")
    }
    # The preflight reports full image lines even when it cannot schedule the sweep.
    signals["image_lines"] = (sections["total"] + 63) // 64
    same(refusal, signals, "refusal footprint")
    verdict = fields(files["extra/pages/point/stdout"])
    require(
        set(verdict) == {"verified", "distinct", "read_bytes"}
        and verdict["verified"] == 1
        and verdict["distinct"] == N
        and verdict["read_bytes"] > 0,
        "grammar point answers",
    )
    return dict(
        sections=sections,
        runs=built["runs"],
        surviving_runs_bytes=source["scratch"],
        sampled_bytes=build_job["temporary_peak_sampled_bytes"],
        build_wall_ns=build_job["wall_ns"],
        build_rss_bytes=build_job["max_rss_bytes"],
        declined_wall_ns=failed["wall_ns"],
        fallback_wall_ns=point["wall_ns"],
        verification_wall_ns=failed["wall_ns"] + point["wall_ns"],
        all_wall_ns=sum(p["wall_ns"] for p in (build_job, failed, point)),
        verify_max_rss_bytes=max(failed["max_rss_bytes"], point["max_rss_bytes"]),
        verification=verdict,
    )
