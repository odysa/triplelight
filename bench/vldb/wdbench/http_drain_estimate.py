#!/usr/bin/env python3
"""Estimate available HTTP tail sizes from a standard same-boot WDBench coverage pair."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from pathlib import Path
import sys
from uuid import UUID

import audit
import audit_pack as wd
from audit_pack import encoded, parse, require, sha, uint
import counts
import http_drain
from prepare import digest

SCOPE = Path(__file__).resolve().parents[2] / "results/vldb-wave68/scope.json"
CAP = wd.LIMITS["max_bytes"]
BODY = {"ok", "oversized_rows", "unsupported_bnode"}


def extract(ids, http):
    workers, sources, boot, budgets = {}, {}, set(), []
    packs = {}
    for mode, root in (("ids", ids), ("http", http)):
        pack = wd.pack(root)
        meta = parse((root / "receipt.json").read_bytes())
        require(pack["suite"] == "full" and list(pack["modes"]) == [mode] and pack["graph"] == wd.DERIVED
                and "crj" not in meta and "http_drain" not in meta, "expected ordinary full sweep")
        boot.add(str(UUID(meta["boot"])))
        budgets.append(pack["budgets"])
        workers[mode] = pack["modes"][mode]["worker_sha256"]
        sources[mode] = pack["inputs_sha256"]["samples.jsonl"]
        packs[mode] = pack
    require(len(boot) == 1 and budgets[0] == budgets[1], "different boot or budgets")
    sizes = counts.extract(packs["ids"], ids)["ids"]
    id_worker = packs["ids"]["modes"]["ids"]
    counts.summarize("ids", id_worker, sizes)
    checks = audit.join(id_worker["outcomes"], packs["http"]["modes"]["http"]["outcomes"], id_worker["outcomes"])
    require(not checks["mismatch_ids"], "answer mismatch")
    raw = (http / "samples.jsonl").read_bytes()
    require(digest(raw) == sources["http"], "changed HTTP ledger")
    data = {}
    for r, n in zip(map(parse, raw.splitlines()), sizes["row_counts"], strict=True):
        if r["status"] == "oversized_rows" and n is not None:
            require(r["observed_rows"] == n, "different cross-mode cardinality")
        data[r["case"]] = [n, r["status"], r.get("bytes"), r["wall_ns"]]
    return dict(format="wdbench-drain-estimate-v1", samples_sha256=sources, workers_sha256=workers,
                boot_sha256=digest(boot.pop().encode()), cases=data)


def validate(data):
    require(data.keys() == {"format", "samples_sha256", "workers_sha256", "boot_sha256", "cases"}
            and data["format"] == "wdbench-drain-estimate-v1" and sha(data["boot_sha256"]), "size input")
    for k in ("samples_sha256", "workers_sha256"):
        require(data[k].keys() == {"http", "ids"} and all(map(sha, data[k].values())), "source identity")
    require(list(data["cases"]) == [c.key for c in wd.ordered("full")], "coverage order")
    for n, status, size, wall in data["cases"].values():
        require(status in wd.FAILURES | {"ok"} and (n is None or uint(n)) and uint(wall, 1), "invalid row")
        if status in BODY:
            require(uint(size, 1) and size <= CAP, "missing complete payload size")
        else:
            require(size is None, "unknown payload size")


def groups(key, width):
    return [(key.split("/")[0], width), width, "all"]


def fit(cases, widths, cap):
    """Bytes per projected cell from complete transfers below the simulated cap."""
    pool = defaultdict(list)
    for key, (n, _, size, wall) in cases.items():
        width = widths[key]
        if n and n >= 1000 and width and size and size <= cap:
            sample = (size, n * width, wall)
            for g in groups(key, width):
                pool[g].append(sample)
    for group in pool.values():
        group.sort(key=lambda row: Fraction(row[0], row[1]))
    return pool


def median_fits(sorted_residual, extra):
    # Keep the middle one or two values as exact byte counts per projected cell.
    count = len(sorted_residual)
    a, b = (Fraction(*sorted_residual[i][:2]) for i in ((count - 1) // 2, count // 2))
    return (a + b) / 2 <= extra


def candidates(cases, widths, cap, extra):
    pool = fit(cases, widths, cap)
    hits, missing, deadline, votes = [], [], [], []
    for key, (n, status, size, _) in cases.items():
        if status != "oversized_bytes" and (size is None or size <= cap):
            continue
        width = widths[key]
        if n is None or not width:
            missing.append(key)
            continue
        model = next((pool[g] for g in groups(key, width) if len(pool[g]) >= 8), [])
        # The controller observed a byte cap. Keep only samples consistent with that observation.
        cells = n * width
        residual = [(b * cells - cap * measured, measured, b, t)
                    for b, measured, t in model if b * cells > cap * measured]
        if not residual:
            missing.append(key)
            continue
        if median_fits(residual, extra):
            hits.append(key)
        eligible = [(s, m, b, t) for s, m, b, t in residual if s <= extra * m]
        votes.append(len(eligible) / len(residual))
        deadline.append(sum(s * t <= http_drain.TIMEOUT_NS * b * m for s, m, b, t in eligible) / len(residual))
    result = dict(train=len(pool["all"]), targets=len(votes) + len(missing), abstain=missing,
                  median_count=len(hits), median_by_family=Counter(k.split("/")[0] for k in hits),
                  size_votes=round(sum(votes), 3), size_and_rate_votes=round(sum(deadline), 3))
    if cap == CAP:
        return dict(**result, median_cases=hits)
    # At a smaller cap, every true fit is observed. Bodies larger than the
    # original limit cannot fit either, since cap + extra <= original limit.
    require(cap + extra <= CAP, "uncensored validation requires a smaller cutoff")
    actual = {key for key, (_, _, size, _) in cases.items() if size and cap < size <= cap + extra}
    result.update(actual_count=len(actual), true_positives=len(actual.intersection(hits)),
                  false_positives=len(set(hits) - actual), missed_including_abstentions=len(actual - set(hits)))
    return result


def report(data):
    validate(data)
    widths = audit.dimensions(parse(SCOPE.read_bytes()))["columns"]
    cases = data["cases"]
    # Even an unbound row occupies '{}' and its delimiter in the result array.
    impossible = [k for k, (n, status, _, _) in cases.items()
                  if status == "oversized_bytes" and n and 3 * n >= CAP + http_drain.LIMIT]
    size = candidates(cases, widths, CAP, http_drain.LIMIT)
    return dict(format="wdbench-drain-model-v1", source_sha256=digest(encoded(data)),
                policy=http_drain.policy(), payload_cap=CAP, impossible_even_empty_rows=impossible,
                estimate=size, sensitivity_extra_mib={str(b): candidates(cases, widths, CAP, b << 20)["median_count"]
                                                     for b in (8, 16, 64, 128)},
                smaller_cap_mib={str(b): candidates(cases, widths, b << 20, b << 20) for b in (4, 8, 16)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("extract")
    build.add_argument("ids", type=Path)
    build.add_argument("http", type=Path)
    build.add_argument("output", type=Path)
    show = commands.add_parser("report")
    show.add_argument("input", type=Path)
    show.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.action == "extract":
        data = extract(args.ids, args.http)
        validate(data)
        with args.output.open("xb") as f, gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as stream:
            stream.write(encoded(data))
    else:
        output = encoded(report(parse(gzip.decompress(args.input.read_bytes()))))
        if args.verify:
            require(args.verify.read_bytes() == output, "estimate drift")
        else:
            sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
