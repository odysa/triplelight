"""Cross-check the held-out WD2 POS audit, independent reconstructions and writer bounds."""
import argparse
import gzip
import json
from pathlib import Path

import admission_replay
import buffer_audit
from check_page_transfer import compare, distinct
import pos_stream
from pos_stream import digest
from stream_certificate import SCENARIOS, parse, require
from wd_journal_source import ENGINE, RAW, RECEIPT, envelope, independent
from writer_replay import ARMS, parse as writers


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-pos-wd-v1"
LEDGER = "006ed95e8944c82a903ff3c36fe3214fd74a63c143c9e268ba3864e9549e441b"
INPUTS = {
    "frames": "f36226a740f1c00ac7fcec27df6d2d55c62678f24835011f4aa3f2d0cc2f4ecd",
    "replica": "319c83bb5c6412711151fe076daadd2f2e9943e7c17369ea5669e113a96354ca",
}
WORKERS = {
    "writer": "10c6d5c804a2295f23292f1a2e348ff314117879c0bdb09700bd23f172acc2b6",
    "price": "af8b4844aea1f55d44ed1c5601a25ae6f25db694109f69ab6bffaa13c622be9b",
    "support": "8f8c84d5a0f6e22c13ae655a1bc7c0eb4913b2994add9ddb985482ea13ea18e7",
    "departure": "8b861dddf005092c9b43e0f89ae6b7b2821af00ed874c6fe789ec7d300752dc9",
    "admission": "a775304448935c9e89075ce03298429f342fac6f1d3a363bbb1603b692a06038",
}
COPY = {"runs": "runs", "direct": "direct", "pressure": "pressure", "oversized": "oversized",
        "inserted": "inserted", "grants": "granted", "peak": "peak_pages", "active": "peak_active"}


def wire(record):
    return json.dumps(record, indent=2).encode()


def evidence(folder):
    path = folder/"holdout.json.gz"
    require(path.stat().st_size <= 1 << 20, "oversized compressed evidence")
    with gzip.open(path, "rb") as stream:
        raw = stream.read((1 << 20) + 1)
    require(len(raw) <= 1 << 20, "oversized aggregate evidence")
    require(digest(raw) == LEDGER, "different aggregate ledger")
    return json.loads(raw)


def verify_sources(data):
    require(set(data) == {"source", *INPUTS, *WORKERS}, "incomplete stage ledger")
    origin = data["source"]
    require(digest(wire(origin) + b"\n") == RECEIPT and origin["binary_sha256"] == ENGINE,
            "different measured source")
    common, lines = buffer_audit.check(origin)
    for key, expected in INPUTS.items():
        require(digest(wire(data[key]) + (b"\n" if key == "replica" else b"")) == expected,
                "different independent reconstruction")
    check = data["replica"]
    require(check["verified_lines"] == len(lines) == 73 and check["choices"] ==
            [s for s in lines if s.startswith("pos_choice ")], "standalone replay failed")
    frames = data["frames"]
    require(frames["records"] == lines and frames["rows"] == pos_stream.WD_ROWS
            and all(frames["journal"][k] == origin["journal"][k] for k in ("raw", "gzip"))
            and frames["journal"]["raw"]["sha256"] == RAW, "wrong Python transcript")
    n = (pos_stream.WD_ROWS + 255)//256
    require(sum(frames["masks"].values()) == n and frames["compact_array_bytes"] == n*14,
            "wrong number of frames")
    for name, sha in WORKERS.items():
        record = data[name]
        allowed = {"version", "rows", "raw", "graph", "host", "input_bytes", "input_sha256",
                   "binary_sha256", "peak_rss_bytes", "wall_ns", "user_s", "sys_s",
                   "block_in", "block_out"}
        tag = {"writer": "verified_lines", "admission": "scope", "support": "prices_sha256"}
        require(set(record) == allowed | {tag.get(name, "prior_sha256")}
                and set(record["host"]) == {"system", "machine", "kernel", "boot_sha256"},
                "unexpected worker data")
        require(record["input_bytes"] == n*8 and record["input_sha256"] == RAW
                and record["binary_sha256"] == sha and record["rows"] == pos_stream.WD_ROWS
                and record["graph"] == pos_stream.WD and record["host"] == data["writer"]["host"]
                and record["peak_rss_bytes"] > 0 and record["wall_ns"] > 0,
                "worker identity or input changed")
    require(data["writer"]["verified_lines"] == 73 and
            data["admission"]["version"] == admission_replay.VERSION
            and data["admission"]["scope"] == "journal", "unrecognized replay mode")
    return parse(common, origin["snapshot"])


def costs(stats, frames):
    base = frames["scans"]["inline"]
    whole = sum(pos_stream.WD_FILES.values())
    cases = {}
    for name, (q, c) in SCENARIOS.items():
        prices = stats["costs"][name]
        row = frames["scans"][name]
        for layout in ("ordered", "scatter"):
            item = prices[layout]
            require(item["extents"] == row[layout] and all(item[k] == row[k] for k in
                    ("stored", "primary", "references", "requests", "donor")), "different scan")
        saved = base["stored"] - row["stored"]
        extra = row["primary"] + row["donor"] - base["primary"]
        more = row["ordered"] + row["requests"] - base["ordered"]
        delta = prices["independent"]["score"] - prices["ordered"]["score"]
        scatter = prices["independent"]["score"] - prices["scatter"]["score"]
        require(delta == 1000*saved - q*(extra + c*more)
                and delta - scatter == q*c*(row["scatter"] - row["ordered"]),
                "incorrect score decomposition")
        bounds = stats["certificates"][name]["ordered"]
        cases[name] = dict(references=row["references"], stored=row["stored"],
                           saved=saved, projected_total=whole-saved, extra_bytes=extra,
                           extra_calls=more, donor_calls=row["requests"], donor_bytes=row["donor"],
                           ordered_gain=delta, scatter_gain=scatter, ordered_admit=delta > 0,
                           scatter_admit=scatter > 0, primary_gap=bounds["read_gap"],
                           score_gap=bounds["upper"] - bounds["lower"])
    return dict(bytes=whole, frames=stats["checked"]["blocks"], rows=pos_stream.WD_ROWS,
                prefixes=base["prefixes"], payload=base["stored"], scan_bytes=base["primary"],
                primary_calls=base["ordered"], chains=base["chains"], placements=cases)


def schedules(data):
    frame = data["frames"]
    forecast = data["writer"]
    price = compare(wire(forecast), data["departure"], data["price"], data["support"], frame)
    require(len(distinct(price, frame)) == 7, "wrong number of distinct placements")
    controls = writers(forecast["raw"], pos_stream.WD_ROWS)
    policies = admission_replay.parse(data["admission"]["raw"], pos_stream.WD_ROWS, False)
    rows = {}
    for name in ARMS:
        row, plans = controls[name], policies[name]
        scalar, pool, bound = row["scalar"], row["pool"], price[name]
        if name != "inline":
            expected = f"pos_choice scenario={name} slots={scalar['slots']} runs={scalar['runs']}"
            require(expected in data["replica"]["choices"], "changed equal slot control")
        old = plans["size0"]
        require(all(old[k] == pool[t] for k, t in COPY.items())
                and all(old[k] == v for k, v in row["vectors"]["dyadic"].items()),
                "baseline pool differs across workers")
        minimum = max(*bound["staged"], bound["bytes"], row["bound"]["lower"])
        require(all(r["runs"] >= minimum for r in plans.values()), "bound exceeds feasible witness")
        vectors = {k: v["batches"] + 2*pool["direct"] + 2 for k, v in row["vectors"].items()}
        require(vectors["dyadic"] == old["calls"], "different dyadic call price")
        rows[name] = dict(original=scalar["original"], equal=scalar["runs"], slots=scalar["slots"],
                          equal_calls=2*scalar["runs"]+2, pooled=pool["runs"], pressure=pool["pressure"],
                          equal_copy=scalar["inserted"]+scalar["moved"], pool_copy=pool["inserted"],
                          gather_copy=row["gather"]["moved"], vectors=vectors,
                          page_bounds=bound, staged_lower=minimum,
                          policies={k: (r["runs"], r["calls"], r["bypass"], r["inserted"])
                                    for k, r in plans.items()})
    return rows


def summarize(data):
    stats = verify_sources(data)
    return dict(layout=costs(stats, data["frames"]), forecast=schedules(data),
                capacity=stats["capacity"], placement=stats["placement"], work=stats["work"])


def pack(source, results, output):
    """Keep aggregate receipts and commitments only. Never add the rank journal."""
    origin = envelope(source)
    data = dict(source=origin)
    for name in (*INPUTS, *WORKERS):
        label = "independent" if name == "frames" else name
        require((results/(label+".exit")).read_text().strip() == "0", "failed worker")
        data[name] = json.loads((results/(name+".json")).read_bytes())
    summary = summarize(data)
    output.mkdir(mode=0o700)
    with (output/"holdout.json.gz").open("xb") as f:
        f.write(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    (output/"summary.json").write_bytes(wire(summary) + b"\n")


def compare_new(data, folder):
    """Compare deterministic counters across hosts while checking each replay's own links."""
    for name in (*INPUTS, *WORKERS):
        file = folder/(name+".json")
        require(file.stat().st_size <= 1 << 20, "oversized replay record")
        row = json.loads(file.read_bytes())
        old = data[name]
        if name in INPUTS:
            require(row == old, "independent records changed")
            continue
        fields = "graph version rows input_sha256 input_bytes raw".split()
        require(all(row[k] == old[k] for k in fields), "different counters in "+name)
        if name in {"price", "departure", "support"}:
            source, key = (("price", "prices_sha256") if name == "support"
                           else ("writer", "prior_sha256"))
            require(row[key] == digest((folder/(source+".json")).read_bytes()),
                    "changed replay dependency")


def verify(folder, source=None, first=None, fresh=None):
    data = evidence(folder)
    result = summarize(data)
    require(wire(result) + b"\n" == (folder/"summary.json").read_bytes(), "summary mismatch")
    if source:
        require(envelope(source) == data["source"] and independent(source/"journal", first)
                == data["frames"], "source replay mismatch")
    if fresh:
        compare_new(data, fresh)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT)
    parser.add_argument("--source", type=Path, help="original private receipt directory")
    parser.add_argument("--compare", type=Path, help="fresh replay directory, compare logical counters")
    parser.add_argument("--pack", type=Path, help="freeze successful worker receipts from this directory")
    parser.add_argument("--first", type=Path, help="verify the original six-arm capture")
    args = parser.parse_args()
    require(args.source or not (args.first or args.pack), "private source required for this operation")
    if args.pack:
        pack(args.source, args.pack, args.folder)
    private = args.source if not args.pack or args.first else None
    report = verify(args.folder, private, args.first, args.compare)
    print("verified", report["layout"]["frames"], "frames and", len(report["forecast"]),
          "placements", "from source" if private else "from receipts")
