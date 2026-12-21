"""Check answer and budget safety, and report every allocation forecast residual."""
import argparse
import csv
import io
import json
from pathlib import Path

from .packed import ROOT, payload
from .reuse import forecast, shapes
from .reuse_run import HEADER, schedule
from .verify import grow


def operating_shape(width, left, right, rows, codec):
    # Two files, one key and a 1 MiB budget. The skewed and miss cases
    # fit well below the writer peak. The dense control grows direct output.
    size = sum(payload(n, width, codec, "small") for n in (left, right))
    writer = 40 + 2*(65536+48) + 8*(width+1)
    peak = writer
    if rows == 48*48:
        index = 40 + 32*48 + 8*64
        reader = 65536 + 24 + 2*40
        output, refused, _ = grow(1 << 20, index+reader, rows, left*right, True)
        if refused:
            raise ValueError("unexpected dense refusal in growth model")
        peak = max(writer, output)
    return peak, size, left+right+3*rows


def read(text):
    source = csv.reader(io.StringIO(text), delimiter="\t")
    if tuple(next(source, ())) != HEADER:
        raise ValueError("unexpected columns")
    inputs = {name: pair for name, _, pair, _, _ in shapes()}
    forecasts = {tuple(map(str, row[:5])): row[5:] for row in forecast()}
    samples = {}
    for order, key in schedule():
        row = next(source, ())
        if len(row) != len(HEADER) or tuple(row[:6]) != (order, *key):
            raise ValueError(f"expected {order} {key}")
        if row[6] != "ok" or row[-4:] != ["1", "1", "1", "0"]:
            raise ValueError(f"failed worker or safety check {order} {key}")
        observed, calls, requested, resizes, peak, spill, materialized = map(int, row[7:14])
        case, codec = key[:2]
        width, rows, decoded, merged, bytes_saved = forecasts[key]
        if observed != rows or (peak, spill, materialized) != operating_shape(
                width, *inputs[case], rows, codec):
            raise ValueError(f"output size or reservation model mismatch {order} {key}")
        if not (0 <= resizes <= calls <= requested and calls > 0):
            raise ValueError(f"invalid allocation counts {order} {key}")
        samples[order, *key] = ((calls, requested, resizes), (decoded+merged, bytes_saved, 0))
    if next(source, None) is not None:
        raise ValueError("unexpected extra rows")
    return samples


def check(text):
    samples = read(text)
    cases = {}
    mismatches = []
    for key, (observed, predicted) in samples.items():
        order, case, codec, ids, decode, merge = key
        if (decode, merge) == ("0", "0"):
            continue
        base, _ = samples[order, case, codec, ids, "0", "0"]
        difference = tuple(x-y for x, y in zip(base, observed))
        if difference != predicted:
            mismatches.append(dict(key=key, predicted=predicted, measured=difference))
        mode = {"10": "reader", "01": "candidate", "11": "both"}[decode+merge]
        group = cases.setdefault(case, {}).setdefault(mode, {
            "calls": predicted[0], "bytes": predicted[1],
            "calls_range": [difference[0]]*2, "bytes_range": [difference[1]]*2,
        })
        for i, field in enumerate(("calls_range", "bytes_range")):
            low, high = group[field]
            group[field] = [min(low, difference[i]), max(high, difference[i])]
    return dict(attempts=len(samples), comparisons=len(samples)*3//4,
                predictions=cases, mismatches=mismatches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", nargs="?", type=Path, default=ROOT / "reuse.tsv")
    print(json.dumps(check(parser.parse_args().capture.read_text()), indent=2, sort_keys=True))
