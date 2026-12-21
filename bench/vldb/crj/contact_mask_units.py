"""Pack and replay native memory boundaries, including every refused attempt."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re

from contact_demo import checksum, require
from contact_mask import ARMS, SOURCE

RECEIPT = "f3a728934a6b18a4810dd599b69590483b118170f24974ca871e71745964445f"
POLICIES = tuple(k.removeprefix("contact-") for k in ARMS[1:])
LIMITS = (0, 1, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384)
SPARSE = (0, 1, 128, 256, 512, 1024, 2048, 4096)


def extract(lines):
    rows = []
    for line in lines:
        match = re.search(r"contact_mask_(limit|sparse) ([^{}]+) (\{.*\})", line)
        if match is None:
            continue
        kind, fields, raw = match.groups()
        metadata = fields.split()
        n, cap, result = metadata[0], *metadata[-2:]
        require(metadata[1:-2] == (["2"] if kind == "limit" else []), "unexpected profile")
        rows.append(dict(kind=kind, n=int(n), cap=int(cap),
                         count=None if result == "none" else int(result), dispatch=json.loads(raw)))
    return dict(source=SOURCE, rows=rows)


def stable(data):
    """Ignore only timers and interleaving of two independent Rust tests."""
    return [(row["kind"], row["n"], row["cap"], row["count"],
             {k: v for k, v in row["dispatch"].items() if not k.endswith("_ns")})
            for kind in ("limit", "sparse") for row in data["rows"] if row["kind"] == kind]


def verify(data):
    rows = data["rows"]
    require(data["source"] == SOURCE and len(rows) == 84, "missing pressure attempts")
    totals = Counter()
    for kind, n, events, offsets in (("limit", 128, 1276, LIMITS), ("sparse", 80, 164, SPARSE)):
        series = [r for r in rows if r["kind"] == kind]
        width = 11 if kind == "limit" else 10
        require(len(series) == len(POLICIES)*width, "bad pressure series")
        for index, plan in enumerate(POLICIES):
            group = series[index*width:(index+1)*width]
            first = group[0]["dispatch"]
            caps = [first["peak_bytes"] - offset for offset in offsets]
            base = first["factor_request"]
            if kind == "sparse":
                caps.extend((base + 2048, base - 1))
            for row, cap in zip(group, caps):
                d = row["dispatch"]
                require((row["cap"], row["n"]) == (cap, n), "wrong budget series")
                require(d["peak_bytes"] <= cap and d["rows"] == n*n, "unfunded query")
                require(d["factor_request"] == base and
                        d.get("contact_policy") == (plan if cap >= base else None), "wrong plan")
                if cap <= base+2048:
                    require(row["count"] is None and d["fallback"] and d["contact"] == "refused"
                            and d["events"] == (16 if cap >= base else 0), "missing refusal")
                    totals["refused"] += 1
                    continue
                require(row["count"] == n*(n-(kind == "sparse")) and not d["fallback"]
                        and d["events"] == events and d["pairs"]+d["contact_bulk"] == n*n,
                        "lost answer under pressure")
                totals["correct"] += 1
                if d.get("mask_limited"):
                    require(0 < d["mask_limited_at"] <= d["mask_queries"] and d["mask_fills"] > 0,
                            "missing partial admission")
                    totals["partial"] += 1
                if d.get("rank_released"):
                    require(kind == "limit" and d["rank_limited"] and
                            (d["rank_released_after"], d["rank_released_calls"], d["pairs"])
                            == (770, 191, 8196), "lost release boundary")
                    totals["released"] += 1
                if d["contact_index_declined"]:
                    require(d["pairs"] == n*n and kind == "sparse", "lost ordered sweep")
                    totals["declined"] += 1
    require(totals == Counter(correct=76, refused=8, partial=12, released=4, declined=7),
            "pressure outcomes changed")
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--pack", type=Path)
    source.add_argument("--replay", type=Path)
    args = parser.parse_args()
    if args.pack:
        data = extract(args.pack.read_text().splitlines())
        verify(data)
        with args.archive.open("xb") as out:
            out.write(gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(),
                                    mtime=0))
    raw = args.archive.read_bytes()
    data = json.loads(gzip.decompress(raw))
    totals = verify(data)
    if not args.pack:
        require(checksum(raw) == RECEIPT, "pressure receipt changed")
    if args.replay:
        fresh = extract(args.replay.read_text().splitlines())
        verify(fresh)
        require(stable(data) == stable(fresh), "non-timing fields changed")
    print(json.dumps(dict(sha256=checksum(raw), totals=totals), sort_keys=True))


if __name__ == "__main__":
    main()
