"""Verify the planted spilled-join ledger, including refusals and retries.

Pinned 64-bit layout: each row holds two IDs and a 24-byte Vec header.
The file writer has a 48-byte buffered output descriptor on this build.
"""
import argparse
import csv
import io
import json
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parents[2] / "results/runtime-accounting/stream"
HEADER = ("case stream ids status limit peak spill aborted refusals refused unwound materialized").split()


def extract(path):
    text = path.read_text()
    if "test result: ok. 3 passed; 0 failed;" not in text:
        raise ValueError("require a complete run of the filtered spill join tests")
    records = [line.split("spill-check ", 1)[1].split() for line in text.splitlines() if "spill-check " in line]
    if len(records) != 16 or any(len(r) != len(HEADER) for r in records):
        raise ValueError("incomplete or malformed run")
    return "\n".join("\t".join(r) for r in [HEADER, *records])


def grow(limit, fixed, answer, maximum, direct):
    """Resident and transient arrays, plus the first denied charge on failure."""
    each = 40 if direct else 64
    headers = each-16
    n = peak = 0
    while n < answer:
        held = fixed+n*each
        old = n*headers
        if held+old > limit:
            return peak, old, held
        available = limit-held-old
        peak = max(peak, held+old)
        if available < each:
            return peak, each, held+old
        next_n = min(n+available//each, max(1, n*2))
        if direct:
            next_n = min(next_n, maximum)
            # The full bound still fits now. Would the next move lose it?
            if fixed+old+maximum*each <= limit < fixed+next_n*headers+maximum*each:
                next_n = maximum
        n = next_n
        peak = max(peak, fixed+old+n*each)
    return peak, 0, 0


def prediction(case, stream, limit, revision):
    if case in ("io", "retry"):
        # The same observed budget is reused after repairing the scratch path.
        peak = 2*(65536+48)+24+2*16+8
        if case == "io":
            return ["storage", peak, 0, 0, 0, 0, peak, 17]
        return ["ok", peak, 17*24, 0, 0, 0, peak, 17+17+3*72]

    left, right = {"left": (4097, 3), "right": (3, 4097), "dense": (48, 48)}[case]
    total = left+right
    target = max(limit//4, 65536)
    count = max(2, (total*40+target-1)//target)
    buffer = min(65536, max(4096, limit//(4*count)))
    answer = 2304 if case == "dense" else 3
    unwind = refusal = 0
    if stream:
        entries = min(left, right)
        metadata = 16*count+8
        writer = metadata+count*(buffer+48)+24
        index = metadata+32*entries+8*(1 << (entries-1).bit_length())
        reader = min(65536, max(4096, (limit-index)//8))
        direct = revision == "direct" and left >= right
        output, refusal, unwind = grow(limit, index+reader+104, answer, left*right, direct)
        peak = max(writer, output)
    else:
        peak = 2*count*buffer
        for amount in (left*48+right*80, answer*56):
            if amount > limit:
                refusal = amount
                break
            peak = max(peak, amount)
    aborted = total*24 if refusal else 0
    rows = total if refusal else total+3*answer
    return ["limit" if refusal else "ok", peak, 24*total, aborted, int(bool(refusal)), refusal, unwind, rows]


def check(text, revision):
    expected = {(name, stream, ids, 168 << 10) for name in ("left", "right")
                for stream in (False, True) for ids in (False, True)}
    expected |= {("dense", stream, False, k << 10) for stream in (False, True) for k in (64, 128, 512)}
    expected |= {(name, True, False, 1 << 20) for name in ("io", "retry")}
    source = csv.reader(io.StringIO(text), delimiter="\t")
    if next(source) != HEADER:
        raise ValueError("unexpected column order")
    counts = {name: {"ok": 0, "limit": 0, "storage": 0} for name in ("legacy", revision)}
    for case, observed, raw, status, bound, *stats in source:
        if observed not in ("true", "false") or raw not in ("true", "false"):
            raise ValueError("invalid switch value")
        key = case, observed == "true", raw == "true", int(bound)
        if key not in expected:
            raise ValueError(f"duplicate or unexpected attempt {key}")
        expected.remove(key)
        predicted = prediction(case, key[1], key[3], revision)
        if predicted != [status, *map(int, stats)]:
            raise ValueError(f"{key} does not match the independent ledger {predicted}")
        counts[revision if key[1] else "legacy"][status] += 1
    if expected:
        raise ValueError(f"missing attempts {expected}")
    return counts


def report():
    return {name: check((DIRECTORY / f"{name}.tsv").read_text(), name) for name in ("tagged", "direct")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    print(extract(args.extract) if args.extract else json.dumps(report(), indent=2, sort_keys=True))
