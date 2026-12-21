#!/usr/bin/env python3
"""Verify the receipt and replay every live byte sample before reducing a build."""

import argparse
import gzip
import json
import math
from pathlib import Path
import re

import hdt_layout as h
from verify_frames import BLOCK, HEADER, DIRECTORY, REFERENCE as DONOR, windows

PICKS = dict(prefix=None, samples=512, width=2, seed=44)


def digest(value):
    h.require(re.fullmatch("[a-f0-9]{64}", value), "digest")


def phase(root, receipt, name, require_success=True):
    p = receipt[name]
    source = root / f"{name}.jsonl.gz"
    h.require(h.sha256(source) == p["samples_sha256"], "samples changed")
    peaks = h.Peaks()
    with gzip.open(source, "rt") as lines:
        for line in lines:
            peaks.observe(json.loads(line))
    for key, value in peaks.report().items():
        h.require(p[key] == value, "sample summary changed " + key)
    log = root / f"{name}.log"
    h.require(h.sha256(log) == p["log_sha256"], "log changed")
    h.require(p["over_soft_cap"] is (p["max_allocated"] > h.SOFT_CAP), "soft cap")
    h.require(0 < p["wall_ns"] <= peaks.last and p["peak_rss"] > 0 and p["sample_interval_ms"] == 100
              and p["pid"] > 0 and p["start_ns"] > 0 and p["timeout_s"] == h.TIMEOUT[name]
              and all(math.isfinite(p[v]) and p[v] >= 0 for v in ("user_s", "sys_s")), "timing")
    io = p["process_io"]
    h.require(all(type(io[k]) is int and io[k] >= 0 for k in
                  ("read_bytes", "write_bytes", "rchar", "wchar", "syscr", "syscw"))
              and min(p["input_blocks"], p["output_blocks"]) >= 0, "process IO")
    if require_success:
        h.require(p["status"] == 0 and p["low_space"] is False and p["timed_out"] is False
                  and p["final_temporary"] == 0 and p["final_output"] > 0, "uncompleted phase")
        if name == "verify":
            h.require(b"snapshot verified" in log.read_bytes().splitlines(), "unverified snapshot")
        else:
            h.require(h.build_trace(log) == receipt["trace"], "trace changed")
    history = receipt["source_resident" if name == "build" else "verify_resident"]
    h.require(1 <= len(history) <= 3 and all(type(v) is int and v >= 0 for v in history)
              and all(history[:-1]) and (len(history) == 3 or not history[-1]), "eviction")
    return dict(cold=history[-1] == 0, seconds=p["wall_ns"] / 1e9, rss=p["peak_rss"],
                status=p["status"], timed_out=p["timed_out"], low_space=p["low_space"],
                over_soft_cap=p["over_soft_cap"], cpu_s=p["user_s"] + p["sys_s"],
                read_bytes=io["read_bytes"], write_bytes=io["write_bytes"],
                temporary=p["max_temporary"], total=p["max_allocated"], min_free=p["min_free"],
                biggest_gap_ms=p["max_gap_ns"] / 1e6)


def traffic(magic, profile, size, priced):
    n = (h.TRIPLES + BLOCK - 1) // BLOCK
    pieces = profile["osp_calls"]
    borrowed = profile["borrowed_rows"]
    pos = profile["pos_bytes"]
    frames = profile["osp_frame_decodes"]
    h.require(profile["frames"] == n and all(type(v) is int and v >= 0 for v in profile.values()), "POS counts")
    h.require(pieces <= frames <= 2 * pieces and pieces <= n, "donor reads")
    h.require(pieces * BLOCK - borrowed in (0, -h.TRIPLES % BLOCK) and borrowed <= h.TRIPLES, "tail")
    h.require(27 * frames <= profile["osp_bytes"] <= (27 + 24 * BLOCK) * frames, "donor request bytes")
    h.require(size == HEADER.size + pos + DIRECTORY.size * n + 32, "POS bytes")
    local = pos - pieces * DONOR.size
    h.require(27 * (n - pieces) <= local <= (n - pieces) * (27 + 24 * BLOCK), "inline payload")
    h.require(not pieces or magic.startswith("RDFPOS"), "unexpected projection")
    h.require(profile["v5_bytes"] + HEADER.size + DIRECTORY.size * n + 32 == 4_723_253_938
              and profile["debit_per_read"] == h.DEBIT, "V5 traffic control")
    violations = profile["over_budget"]
    largest, total = profile["largest_excess"], profile["total_excess"]
    h.require(violations <= n and (violations == 0) == (largest == 0) and
              max(largest, violations) <= total <= largest * violations, "inconsistent excess")
    if priced:
        h.require(not violations and pos + profile["osp_bytes"] + h.DEBIT * pieces <= profile["v5_bytes"],
                  "POS admission exceeded the V5 frame budget")
    return pos + profile["osp_bytes"]


def construction(report):
    trace = report["trace"]
    if report["arm"] == "main" and not trace:
        return []
    settings = report["build_env"]
    expected = {"codes"}
    table = trace["codes"]
    width = 4 if "TL_BUILD_CODES" in settings else 8
    bitmap = (h.CODES + 63) // 64 * 8
    h.require(table["count"] == h.CODES and table["width"] == width and table["bitmap"] == bitmap
              and table["budget"] >= h.CODES * width + bitmap, "code translation")
    if "TL_BUILD_TERMS" in settings:
        expected.add("terms")
        terms = trace["terms"]
        h.require(terms["bytes"] > 0 and terms["runs"] >= terms["max_chains"] > 0
                  and terms["merge_bytes"] > 0, "term runs")
        fallback = terms["merge_bytes"] > min(table["budget"], 128 << 20) or terms["max_chains"] > 512
        h.require(terms["fallback"] is fallback, "term fallback")
    if "TL_BUILD_RUNS" in settings:
        for name in h.FILES[2:]:
            if report["files"][name]["magic"].startswith("RDFPOS"):
                continue
            expected.add(name)
            rows = trace[name]
            h.require(rows["rows"] == h.TRIPLES and rows["runs"] >= rows["chains"] > 0
                      and 0 < rows["capacity"] <= 512, "order coverage")
            h.require(rows["fallback"] is (rows["chains"] > rows["capacity"]), "merge fallback")
            packed = settings["TL_BUILD_RUNS"] == "packed"
            pages = (h.TRIPLES + 255) // 256
            h.require(rows["packed"] is packed and 0 < rows["bytes"] <=
                      12 * h.TRIPLES + 6 * (pages + rows["runs"] - 1), "run encoding")
            if not packed:
                h.require(rows["bytes"] >= 12 * h.TRIPLES + 6 * pages, "plain tape")
    h.require(set(trace) == expected, "unexpected construction stage")
    return sorted(k for k, v in trace.items() if v.get("fallback"))


def dictionary(report):
    if "TL_TERM_PACK" not in report["build_env"]:
        h.require("term_audit" not in report, "unexpected dictionary audit")
        return
    a = report["term_audit"]
    digest(a["lean_sha256"])
    h.require(a["before"] == 3_086_177_252 and a["after"] == report["files"]["dictionary.unified"]["bytes"]
              and a["before"] - a["after"] == a["saved_bytes"] >= a["iri_changes"] >= 0, "IRI bytes")
    h.require(0 < a["blocks"] <= a["terms"] <= min(256 * a["blocks"], h.CODES)
              and 0 < a["iri_blocks"] <= a["blocks"] and a["iri_changes"] <= a["iri_blocks"]
              and a["iri_blocks"] <= a["iri_terms"] <= min(256 * a["iri_blocks"], a["terms"]),
              "IRI coverage")


def files(report):
    arm = report["arm"]
    snapshot = report["files"]
    expected = h.check_files(arm, snapshot)
    h.require(report["pos_fallback"] is (expected != h.formats(arm)), "POS fallback")
    for name, item in snapshot.items():
        digest(item["sha256"])
        h.require(type(item["bytes"]) is int and item["bytes"] > 0, "file size")
    dictionary(report)
    size = sum(row["bytes"] for row in snapshot.values())
    h.require(size == report["bytes"], "size")
    frames = (h.TRIPLES + BLOCK - 1) // BLOCK
    picked = [i for window in windows(frames, **PICKS) for i in window]
    count = sum(min(BLOCK, h.TRIPLES - i * BLOCK) for i in picked)
    h.require(report["ordinal_selection"] == PICKS, "selection drift")
    for (name, magic), data in zip(expected.items(), report["orders"], strict=True):
        h.require(data["order"] == name and data["rows"] == h.TRIPLES and data["full"] is False and
                  data["checked_blocks"] == len(picked) and data["checked_rows"] == count, "coverage")
        h.require(data["formats"] == ["RDFIDX05", magic] and snapshot[name]["magic"] == magic, "encoding")
        digest(data["checked_sha256"])
        a, b = data["identities"]
        digest(a)
        digest(b)
        if snapshot[name]["sha256"] == h.SOURCE[name]:
            h.require(a == b, "reference directory changed")
    h.require(len(report["dictionary_ids"]) == 2, "missing dictionary identity")
    for identity in report["dictionary_ids"]:
        digest(identity)
    h.check_manifests(report)
    return size


def inspect(root):
    report = json.loads((root / "receipt.json").read_bytes())
    arm = report["arm"]
    h.require(report["format"] == "wdbench-hdt-layout-v2" and report["complete"] is True, "unfinished import")
    h.require(arm in h.ARMS and report["build_env"] == h.env_for(arm), "flags")
    h.require(report["workers"] == 1 and report["verify_cache_mib"] == 128 and
              report["sampling_columns"] == list(h.COLUMNS) and report["soft_cap"] == h.SOFT_CAP
              and report["low_space"] == h.LOW_SPACE and report["free_before"] > h.SOFT_CAP + h.LOW_SPACE,
              "protocol")
    variant = h.HERE / "wdbench/variant.json"
    h.require(report["variant_sha256"] == h.sha256(variant) and report["variant"] == "derived-55-v1"
              and report["original"] == h.REFERENCE and report["triples"] == h.TRIPLES and
              report["source_sha256"] == json.loads(variant.read_bytes())["hdt_sha256"], "source graph")
    h.require(set(report["binaries"]) == {"triplelight-import-hdt", "triplelight"}, "tools")
    h.require(set(report["scripts"]) == {"hdt_layout.py", "layout_trials.py", "verify_frames.py",
                                       "check_packed.py", "storage.py"}, "drivers")
    for value in [*report["binaries"].values(), *report["scripts"].values()]:
        digest(value)
    if report["revision"] is not None:
        h.require(re.fullmatch("[0-9a-f]{40}", report["revision"]), "revision")
    size = files(report)
    pos = report["files"]["pos"]
    profile = report["pos_traffic"]
    payload = traffic(pos["magic"], profile, pos["bytes"], "TL_POS_CALL_BYTES" in report["build_env"])
    build = phase(root, report, "build")
    verify = phase(root, report, "verify")
    h.require(report["build"]["start_ns"] + report["build"]["last_sample_ns"]
              < report["verify"]["start_ns"], "overlapping phases")
    h.require(report["build"]["final_output"] == report["verify"]["final_output"], "output drift")
    metrics = dict(arm=arm, bytes=size, bytes_per_triple=size / h.TRIPLES, pos_scan_bytes=payload,
                   pos_debit_bytes=payload + profile["osp_calls"] * h.DEBIT,
                   pos_over_budget=profile["over_budget"], pos_largest_excess=profile["largest_excess"],
                   pos_fallback=report["pos_fallback"], construction_fallbacks=construction(report),
                   dictionary_bytes=report["files"]["dictionary.unified"]["bytes"],
                   temporary_per_store=build["temporary"] / size,
                   triples_per_second=h.TRIPLES / build["seconds"], build=build, verify=verify)
    return report, metrics


def mirrored(arms):
    n = len(arms) // 2
    return (n >= 2 and len(arms) == 2 * n and arms == arms[::-1]
            and len(set(arms)) == n and "main" in arms)


def compare(roots, panel=False, main_revision=None):
    if panel or main_revision is not None:
        h.require(main_revision and re.fullmatch("[0-9a-f]{40}", main_revision),
                  "expected --main-revision with a registered full commit hash")
    invariant = {}
    metrics = []
    end = 0
    for root in roots:
        report, row = inspect(root)
        arm = row["arm"]
        if main_revision:
            h.require(report["revision"] and (report["revision"] == main_revision) == (arm == "main"),
                      "wrong baseline revision")
        for key in ("boot", "kernel", "architecture", "scripts"):
            h.require(invariant.setdefault(key, report[key]) == report[key], key + " changed")
        for field in ("binaries", "revision"):
            key = field, arm == "main"
            h.require(invariant.setdefault(key, report[field]) == report[field], field + " changed")
        run = report["build"]["start_ns"]
        h.require(("start", run) not in invariant, "reused import receipt")
        invariant["start", run] = True
        if panel:
            h.require(report["revision"] and run > end and row["build"]["cold"] and row["verify"]["cold"],
                      "panel requires source pins, chronological order and verified cold starts")
        end = report["verify"]["start_ns"] + report["verify"]["last_sample_ns"]
        iri = "TL_TERM_PACK" in report["build_env"]
        price = report["build_env"].get("TL_POS_CALL_BYTES")
        if iri:
            audit = report["term_audit"]
            h.require(invariant.setdefault("terms", audit) == audit, "different normalized dictionary")
        for data in report["orders"]:
            name = data["order"]
            probe = data["checked_sha256"], data["identities"][0]
            h.require(invariant.setdefault(name, probe) == probe, "different ordinal answers")
            file = report["files"][name]
            key = name, file["magic"], price if file["magic"].startswith("RDFPOS") else None
            h.require(invariant.setdefault(key, file) == file, "different " + name + " build")
        key = "layout", h.ARMS[arm][0], price, iri
        h.require(invariant.setdefault(key, report["files"]) == report["files"], "repeat drift")
        metrics.append(row)
    if panel:
        h.require(mirrored([r["arm"] for r in metrics]), "expected one mirrored block including main")
        h.require(invariant["binaries", True]["triplelight-import-hdt"]
                  != invariant["binaries", False]["triplelight-import-hdt"], "same main executable")
    return metrics


def failure(root):
    report = json.loads((root / "receipt.json").read_bytes())
    h.require(report["complete"] is False and report["arm"] in h.ARMS, "expected incomplete experiment")
    result = dict(arm=report["arm"], complete=False, error=report.get("error", "interrupted"))
    for name in h.TIMEOUT:
        if name in report:
            result[name] = phase(root, report, name, require_success=False)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--main-revision", help="registered full source hash of this campaign's main")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--panel", action="store_true", help="require a single cold, mirrored same-boot block")
    mode.add_argument("--failures", action="store_true", help="inspect incomplete receipts separately")
    args = parser.parse_args()
    rows = [failure(root) for root in args.runs] if args.failures else compare(args.runs, args.panel, args.main_revision)
    print(json.dumps(rows, sort_keys=True, indent=2))
