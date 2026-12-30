"""Verify the historical compact records and independently replay lane accounting."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import PAGE_SIZES, STRIDE, controls, page_model, reconstruct, require, schedule, selector
from chart import diagram

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
BASE = "279bbc2e6f1fcf223665582d4a007eb7059ea2343b909ff2562e9d7096e3ba0d"
SOURCE = "2fec102aa6ad45a7ffa17d7b651ce40c1b832dbb527350a3d4ceebf1d5a742a2"
BUILD = "487c140ebb893fbbd5549d99bfb79efab4ad998d14a2640d55e2f614b9c6fe31"
GATE = "74635c5110798b22c68cb2c2ec4c3e85f7c9d94c6c068a0be491fa49dc4ef273"
RECEIPTS = {
    "weave": "97bc96b4111ad4db4b44cd8515ba0d2ce58dfcf9c334d4a27802378367d50954",
    "adaptive": "bc165995d73c46322eff80fc4154de8062c12f8f663475bfc3bf720e38abb6d6",
}
DIGEST = re.compile(r"[a-f0-9]{64}")
COUNTERS = {
    "words",
    "landmarks",
    "pivots",
    "segments",
    "worst",
    "checked",
    "trusted",
    "checks",
    "check_reads",
    "matched_slots",
    "switched_lanes",
    "scan_fields",
} | {
    f"{name}_{p}"
    for p in PAGE_SIZES
    for name in (
        "residual_pages",
        "peak",
        "scan_pages",
        "all_lane_pages",
        "slots_in_residual_page_losing_lanes",
    )
}


def small(path):
    require(path.is_file() and not path.is_symlink(), "ordinary receipt " + path.name)
    maximum = 1024 * 1024
    require(path.stat().st_size <= maximum, "large receipt " + path.name)
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    require(len(data) <= maximum, "receipt grew")
    return data


def verified(path, seal):
    raw = small(path)
    require(sha256(raw).hexdigest() == seal, "digest " + path.name)
    return raw


def canonical(record):
    return (json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def document(path, seal):
    raw = verified(path, seal)
    item = json.loads(raw)
    require(isinstance(item, dict) and canonical(item) == raw, "JSON " + path.name)
    return item


def manifest(path, seal):
    entries = {}
    for line in verified(path, seal).decode("ascii").splitlines():
        hexdigest, name = line.split("  ")
        require(name and name not in entries and DIGEST.fullmatch(hexdigest), "manifest entry")
        entries[name] = hexdigest
    return entries


def historical_worker(source):
    build = manifest(EVIDENCE / "build.sha256", BUILD)
    files = manifest(EVIDENCE / "sources.sha256", build["files"])
    require(files == {k: v for k, v in source.items() if k.endswith(".rs")}, "native sources")
    verified(EVIDENCE / "toolchain.txt", build["toolchain"])
    for name in ("build.rc", "buildtests.rc", "tests.rc"):
        require(build[name] == sha256(b"0\n").hexdigest(), "build status")
    gate = manifest(EVIDENCE / "gate.sha256", GATE)
    for version in ("3.12", "3.14"):
        verified(EVIDENCE / "gate.txt", gate[f"python{version}.log"])
        fixture = json.loads(
            verified(EVIDENCE / "fixture.json", gate[f"toy-python{version}/passed.json"])
        )
        require(fixture["exe"] == build["worker"], "fixture worker")
        require(
            fixture["results"]
            == {k: dict(lanes=25, points=71, invalid_exit=101) for k in RECEIPTS},
            "fixture controls",
        )
    return build["worker"]


def inputs(base, kit):
    source = manifest(kit / "SHA256SUMS", SOURCE)
    worker = historical_worker(source)
    control = document(base / "verified.json", BASE)
    storage = document(base / "storage.json", control["hashes"]["storage.json"])
    require(control["bytes"] == storage["bytes"], "image size")
    lanes = reconstruct(verified(base / "pack.tsv", control["hashes"]["pack.tsv"]), storage)
    require(schedule(lanes) == verified(kit / "geometry.tsv", source["geometry.tsv"]), "lane sizes")
    bound = controls(lanes, storage)
    pages = {p: page_model(lanes, p) for p in PAGE_SIZES}
    bound["locality"] = {str(p): record["full"] for p, record in pages.items()}
    require(canonical(bound) == verified(kit / "budget.json", source["budget.json"]), "budget")
    require(len(lanes) == 30673 and bound["slots"] == 937257820, "scope")
    return dict(
        lanes=lanes,
        bound=bound,
        pages=pages,
        image=control["image_sha256"],
        worker=worker,
        checks=sum(lane.checks() for lane in lanes),
        fields=sum(lane.length * (lane.length + 1) // 2 for lane in lanes),
        short=sum(lane.length for lane in lanes if lane.length <= STRIDE),
    )


def receipt(folder, seal):
    for name in ("audit.err", "build.err"):
        require(not small(folder / name), "worker diagnostics")
    return document(folder / "verified.json", seal)


def positive(value):
    return type(value) is int and value > 0


def check_arm(mode, r, inp):
    b, t = inp["bound"], r["totals"]
    n = b["slots"]
    require(r["mode"] == mode and r["package_sha256"] == SOURCE, "arm identity")
    require(r["image_sha256"] == inp["image"], "coarse identity")
    require(
        DIGEST.fullmatch(r["sidecar_sha256"]) and DIGEST.fullmatch(r["worker_sha256"]),
        "worker pins",
    )
    require(
        set(t) == COUNTERS and all(type(v) is int and v >= 0 for v in t.values()), "counter set"
    )
    require(
        all(positive(r[k]) for k in ("numeric_cap", "numeric", "sidecar_bytes", "sidecar_upper")),
        "size fields",
    )
    size = b["components"]["directory"] + 8 * t["words"]
    require(size == r["sidecar_bytes"] <= r["sidecar_upper"] == b["woven_upper"], "sidecar")
    require(
        r["numeric"] == b["measured"] + size <= r["numeric_cap"] == 4 * b["rows"], "numeric cap"
    )
    strides = r["slots_by_stride"]
    require(
        all(
            k in {str(s) for s in range(1, STRIDE + 1)} and positive(v) for k, v in strides.items()
        ),
        "stride syntax",
    )
    require(sum(strides.values()) == n == t["matched_slots"], "slot coverage")
    require(strides.get(str(STRIDE), 0) >= inp["short"], "short lanes")
    if mode == "weave":
        require(strides == {"14": n}, "fixed stride")
    switched = t["switched_lanes"]
    require(switched <= b["lanes"] and 2 * switched <= t["pivots"], "pivot count")
    require(15 * t["pivots"] + inp["short"] <= strides["14"], "pivot mass")
    require((t["pivots"] == 0) == (switched == 0), "rotation")
    require(t["landmarks"] <= t["segments"] <= n, "segments")
    require(t["segments"] >= b["lanes"] and t["scan_fields"] == inp["fields"], "prefix fields")
    require(1 <= t["worst"] <= STRIDE, "worst segment")
    require(
        t["checks"] == inp["checks"]
        and t["checks"] <= t["check_reads"] <= t["checks"] * t["worst"],
        "point sample",
    )
    checked, trusted = t["checked"], t["trusted"]
    limit = sum(int(k) * v for k, v in strides.items())
    require(
        n <= checked <= limit and checked - n <= trusted <= min(checked, limit - n), "field bounds"
    )
    # Checked work is a second moment of integral segment lengths summing to n.
    require(checked * t["segments"] >= n * n and (checked - n) % 2 == 0, "segment moment")
    require(checked <= (t["worst"] + 1) * n - t["worst"] * t["segments"], "moment ceiling")
    if mode == "weave":
        require((checked - trusted) % STRIDE == 0, "full arcs")

    for p in PAGE_SIZES:
        geometry = inp["pages"][p]
        require(t[f"scan_pages_{p}"] == geometry["prefix"], "prefix pages")
        peak = t[f"peak_{p}"]
        require(1 <= peak <= 2 * t["worst"], "peak pages")
        require(
            n <= t[f"residual_pages_{p}"] <= min(peak * n, geometry["sizes"]["max_residual"]),
            "residual pages",
        )
        require(
            geometry["sizes"]["nonempty"]
            <= t[f"all_lane_pages_{p}"]
            <= geometry["sizes"]["max_meta"],
            "index pages",
        )
        require(
            t[f"slots_in_residual_page_losing_lanes_{p}"] <= geometry["sizes"]["possible_loss"],
            "losing slots",
        )
    for key in ("residual_pages", "all_lane_pages", "peak", "scan_pages"):
        require(t[f"{key}_16384"] <= t[f"{key}_4096"] <= 4 * t[f"{key}_16384"], "nested pages")


def repeats(root, seals, original):
    """Fresh records may change executable digest only. Never open the large files."""
    workers = set()
    for mode, seal in seals.items():
        candidate = receipt(root / (mode + "01"), seal)
        exe = candidate["worker_sha256"]
        require(DIGEST.fullmatch(exe), "fresh binary")
        require(
            canonical(candidate) == canonical(dict(original[mode], worker_sha256=exe)),
            "repeat " + mode,
        )
        workers.add(exe)
    require(len(workers) == 1, "fresh worker mismatch")


def tsv(rows):
    keys = tuple(rows[0])
    lines = ["\t".join(keys)]
    for row in rows:
        require(tuple(row) == keys, "inconsistent table fields")
        lines.append("\t".join(str(row[k]) for k in keys))
    return ("\n".join(lines) + "\n").encode("ascii")


def ratio(a, b):
    return f"{a / b:.6f}"


def cost_row(r):
    t = r["totals"]
    n = t["matched_slots"]
    return dict(
        mode=r["mode"],
        sidecar_B=r["sidecar_bytes"],
        cap_B=r["sidecar_upper"],
        numeric_B=r["numeric"],
        spare_B=r["numeric_cap"] - r["numeric"],
        numeric_B_per_triple=ratio(r["numeric"], r["numeric_cap"] // 4),
        slots=n,
        switched_lanes=t["switched_lanes"],
        pivots=t["pivots"],
        landmarks=t["landmarks"],
        segments=t["segments"],
        unmarked_cycles=t["segments"] - t["landmarks"],
        scan=t["scan_fields"],
        checked=t["checked"],
        trusted=t["trusted"],
        prefix_mean=ratio(t["scan_fields"], n),
        checked_mean=ratio(t["checked"], n),
        trusted_mean=ratio(t["trusted"], n),
        max_checked=t["worst"],
        full_stride_slots=t["checked"] - t["trusted"],
        sampled_points=t["checks"],
        sample_checked_reads=t["check_reads"],
        sample_mean=ratio(t["check_reads"], t["checks"]),
    )


def page_row(r, p):
    t = r["totals"]
    n = t["matched_slots"]
    scan = t[f"scan_pages_{p}"]
    hits = t[f"residual_pages_{p}"]
    meta = t[f"all_lane_pages_{p}"]
    lost = t[f"slots_in_residual_page_losing_lanes_{p}"]
    return dict(
        page_B=p,
        mode=r["mode"],
        slots=n,
        prefix=scan,
        checked_residual=hits,
        peak=t[f"peak_{p}"],
        losing_lane_slots=lost,
        losing_percent=ratio(100 * lost, n),
        lane_charge=meta,
        directory_charge=2 * n,
        residual_percent=ratio(100 * hits, scan),
        with_lane_percent=ratio(100 * (hits + meta), scan),
        with_two_percent=ratio(100 * (hits + meta + 2 * n), scan),
        lane_margin=scan - hits - meta,
        two_margin=scan - hits - meta - 2 * n,
        metadata_break_even_mean=ratio(scan - hits, n),
    )


def outputs(inp, records):
    plans, pages, geometry = [], [], []
    for mode, r in records.items():
        check_arm(mode, r, inp)
        require(r["worker_sha256"] == inp["worker"], "historical binary")
    for p in PAGE_SIZES:
        geo = inp["pages"][p]
        for assumption, projection in geo["census"].items():
            geometry.append(
                dict(
                    page_B=p,
                    metadata=assumption,
                    prefix=geo["prefix"],
                    straddlers=geo["sizes"]["split"],
                    strict_points_floor=projection["lower_strict"],
                    selected_lanes=projection["chosen_lanes"],
                    selected_slots=projection["chosen_slots"],
                    always_upper=projection["upper_all"],
                    selected_upper=projection["upper_choice"],
                )
            )
        for r in records.values():
            pages.append(page_row(r, p))
            counts = r["slots_by_stride"]
            nominal = int(max(counts, key=counts.get))
            result = selector(inp["lanes"], p, counts, nominal)
            if nominal == STRIDE:
                fixed = geo["census"]["lane_plus_two"]
                require(
                    result["saved_floor"] == geo["prefix"] - fixed["upper_choice"], "fixed policy"
                )
            plans.append(dict(mode=r["mode"], **result))
    return {
        "costs.tsv": tsv([cost_row(r) for r in records.values()]),
        "pages.tsv": tsv(pages),
        "strides.tsv": tsv(
            [
                {
                    "stride": s,
                    **{m: r["slots_by_stride"].get(str(s), 0) for m, r in records.items()},
                }
                for s in range(1, STRIDE + 1)
            ]
        ),
        "geometry.tsv": tsv(geometry),
        "selection.tsv": tsv(plans),
        "pages.svg": diagram(pages),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=HERE.parent / "incidence-coarse-01/evidence")
    parser.add_argument(
        "--core", type=Path, default=HERE.parent / "incidence-inverse-source-01/core"
    )
    parser.add_argument("--runs", type=Path, help="directory holding fresh weave01 and adaptive01")
    parser.add_argument("--weave-seal", help="SHA-256 of a fresh weave01/verified.json")
    parser.add_argument("--adaptive-seal", help="SHA-256 of a fresh adaptive01/verified.json")
    parser.add_argument("--test", action="store_true")
    parser.add_argument(
        "--print",
        dest="show",
        choices=(
            "costs.tsv",
            "pages.tsv",
            "strides.tsv",
            "geometry.tsv",
            "selection.tsv",
            "pages.svg",
        ),
    )
    args = parser.parse_args()
    present = sum(v is not None for v in (args.runs, args.weave_seal, args.adaptive_seal))
    if present not in (0, 3):
        parser.error("provide --runs and both fresh seals together")
    inp = inputs(args.base, args.core)
    original = {k: receipt(EVIDENCE / (k + "01"), v) for k, v in RECEIPTS.items()}
    results = outputs(inp, original)
    for name, raw in results.items():
        require(small(HERE / name) == raw, "derived output " + name)
    if args.runs:
        repeats(args.runs, dict(weave=args.weave_seal, adaptive=args.adaptive_seal), original)
    if args.test:
        from tests import exercise

        exercise(inp, original)
    if args.show:
        sys.stdout.buffer.write(results[args.show])
    else:
        print(
            "Checked 30,673 lanes, 937,257,820 positions per arm, two receipts, five tables and one diagram"
        )


if __name__ == "__main__":
    main()
