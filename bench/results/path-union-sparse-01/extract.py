"""Check private originals and reproduce the public projection without running a worker."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from packet import (
    FINAL,
    KITS,
    PATCH,
    SOURCE,
    anchors,
    captures,
    digest,
    file_hash,
    listing,
    need,
    pinned,
    receipt,
    reference,
    report,
    stable_hash,
    verify_kit,
    wire,
)


def project_index(original):
    reduced = reference.one(original)
    for build, pair in reduced["binaries"].items():
        for api, entry in pair.items():
            entry["path"] = build + "/" + api
    return wire(reduced)


def measure(base, jobs, previous):
    measurements = []
    for job in jobs:
        worker = base / "run" / job["name"]
        end = reference.one(worker / "receipt.json")
        launch = reference.one(worker / "launch.json")
        need(previous < launch["enter_ns"] < end["ready_ns"] < end["leave_ns"], "overlap")
        previous = end["leave_ns"]
        clocks = []
        if job["block"]:
            raw = (worker / "samples.jsonl").read_bytes()
            need(digest(raw) == end["samples_sha"], "sample changed")
            for line in raw.splitlines():
                row = reference.parse(line)
                clocks.append([row["record"][job["api"] + "_ns"], row["end_ns"] - row["start_ns"]])
        measurements.append([end["peak_rss_bytes"], clocks])
    return measurements, previous


def extract(root):
    """Use both original validators before publishing durations and resident peaks."""
    verify_kit()
    pinned(root / "intake01.diff", PATCH)
    pinned(root / "SOURCE.sha256", SOURCE)
    pinned(root / "bound/SHA256SUMS", KITS["producer"])
    reports = {}
    index_bytes = {}
    prior = 0
    for key in FINAL:
        pre, final, summary = anchors(root, key)
        for manifest in (pre, final):
            for name, h in manifest.items():
                pinned(root / name, h)
        matrix = root / ("matrix" + key)
        stamp = pre[f"matrix{key}/registration.json"]
        for step in ("run", "report"):
            pinned(matrix / (step + ".started"), stamp)
        registered = matrix / "registration.json"
        index_bytes[key] = project_index(registered)
        index = reference.registration_index(registered, stamp, key == "02")
        release = listing(root / "release01/SHA256SUMS", final["release01/SHA256SUMS"])
        for flavor, build in (("stock", "base"), ("patch", "patch")):
            for api, exe in (("ids", "wdbench-ids"), ("http", "triplelight")):
                need(
                    index["binaries"][flavor][api]["sha"] == release[f"{build}/release/{exe}"],
                    "build receipt",
                )
        packets = []
        panels = reference.panels(matrix, index, key == "02", root / "bound")
        for panel, original in zip(panels, summary["profiles"], strict=True):
            p, *_, jobs, plan = panel
            name = p["name"]
            pin = index["plans"][name]
            base = matrix / name
            capture = captures.extract(base / "run", p, jobs, plan)
            need(wire(capture) == wire(receipt(key, name)), "public answer archive")
            grade = captures.evaluate(capture, panel, pin)
            need(grade["admission"], "answer gate")
            packets.append(grade)
            published = base / "report.json"
            audit = report.audit(base / "plan", pin, base / "run")
            need(
                audit["valid"] and not audit["unsafe"] and audit["coverage"] == original["coverage"],
                "controller",
            )
            need(wire(audit) == published.read_bytes(), "use acquisition interpreter for exact report")
            observations, prior = measure(base, jobs, prior)
            reports[name] = dict(
                workers=observations, report=file_hash(published), stable=stable_hash(audit)
            )
        need(digest(wire(packets)) == final[f"truth{key}.json"], "original audit")
    return index_bytes, wire(reports)


def main():
    from packet import INDEX, OBSERVATIONS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    raw, measures = extract(parser.parse_args().root.resolve())
    need(
        {k: digest(v) for k, v in raw.items()} == INDEX and digest(measures) == OBSERVATIONS,
        "projection drift",
    )
    print("Verified original registrations, measurements and answer receipts.")


if __name__ == "__main__":
    main()
