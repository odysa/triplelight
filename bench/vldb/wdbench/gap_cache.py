"""Bind the two Linux file-residency observations surrounding a WDBench campaign."""

import json

from .gap_provenance import STORE
from audit_pack import parse, require, sha, uint
from prepare import digest


def collect(root):
    # The kernel procfile includes a newline. run.py records the stripped UUID.
    # Compare the originals here, before dropping the private UUID from the pack.
    boot = parse((root / "receipt.json").read_bytes())["boot"]
    result = {"boot_sha256": digest(boot.encode())}
    for key in ("before", "after"):
        path = root.with_name(f"{root.name}.{key}.json")
        raw = path.read_bytes()
        sample = parse(raw)
        require(raw == (json.dumps(sample, sort_keys=True, indent=2) + "\n").encode(), "noncanonical residency")
        require(sample["boot"] == digest((boot + "\n").encode()), "different residency boot")
        result[key] = sample
    code = parse(root.with_name(root.name + ".status").read_bytes())
    return dict(result, exit_code=code)


def inventory(sample, manifest):
    require(sample.keys() == {
        "boot", "manifest_sha256", "start_ns", "end_ns", "page_size", "advise_requested",
        "bytes_after_advice", "files", "observed_cold", "observed_resident",
    }, "residency fields")
    require(sha(sample["boot"]) and sample["manifest_sha256"] == manifest, "residency identity")
    start, end, size = sample["start_ns"], sample["end_ns"], sample["page_size"]
    require(uint(start, 1) and uint(end, start) and uint(size, 1) and not size & (size - 1), "residency clock or pages")
    files = sample["files"]
    require(files.keys() == STORE, "residency files")
    for f in files.values():
        require(f.keys() == {"bytes", "pages", "resident"} and uint(f["bytes"], 1)
                and uint(f["pages"], 1) and f["pages"] == (f["bytes"] + size - 1) // size
                and uint(f["resident"]) and f["resident"] <= f["pages"], "invalid page count")
    require(files["MANIFEST"]["bytes"] == 170, "manifest size")
    total = sum(f["pages"] for f in files.values())
    live = sum(f["resident"] for f in files.values())
    require(sample["observed_cold"] is (live == 0) and sample["observed_resident"] is (live == total),
            "incorrect residency claim")
    advised, remaining = sample["advise_requested"], sample["bytes_after_advice"]
    require(type(advised) is bool and (
        (uint(remaining) and remaining % size == 0 and remaining <= total * size) if advised else remaining is None
    ), "advice receipt")
    return {name: f["bytes"] for name, f in files.items()}, live, total


def replay(report):
    evidence = report["residency"]
    config = report["config"]
    require(evidence.keys() == {"boot_sha256", "exit_code", "before", "after"}
            and evidence["boot_sha256"] == config["boot_sha256"]
            and uint(evidence["exit_code"]) and evidence["exit_code"] <= 255, "residency metadata")
    before, after = evidence["before"], evidence["after"]
    sizes, first, total = inventory(before, config["manifest_sha256"])
    end_sizes, last, _ = inventory(after, config["manifest_sha256"])
    require(before["boot"] == after["boot"] and sizes == end_sizes and before["page_size"] == after["page_size"]
            and not after["advise_requested"], "incompatible residency observations")
    duration = after["start_ns"] - before["end_ns"]
    require(duration > 0 and sum(row["wall_ns"] for row in report["samples"]) <= duration,
            "request times outside residency window")
    return dict(exit_code=evidence["exit_code"], observed_cold=first == 0, requested_cold=before["advise_requested"],
                before_pages=first, after_pages=last, total_pages=total, page_size=before["page_size"],
                store_bytes=sum(sizes.values()), interval_ns=duration)


def cohort(packs):
    """Four sweeps can be compared only with a single preconditioning rule."""
    if not any("residency" in pack for pack in packs.values()):
        return {}
    identity, previous, result = None, 0, {}
    for name, pack in packs.items():
        require("residency" in pack, "partial residency cohort")
        evidence = pack["residency"]
        before = evidence["before"]
        current = (before["boot"], before["page_size"], before["advise_requested"],
                   {k: v["bytes"] for k, v in before["files"].items()})
        identity = identity or current
        require(identity == current and previous < before["start_ns"], "incompatible or overlapping sweeps")
        previous = evidence["after"]["end_ns"]
        result[name] = pack["summary"]["residency"]
    return result
