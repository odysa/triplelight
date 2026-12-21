#!/usr/bin/env python3
"""Phase inventory for the stitched reverse builder. Excludes RSS overhead."""

import argparse
import json
from pathlib import Path


def ceildiv(x, y):
    return (x + y - 1) // y


def packed(n, w):
    return 8 * ceildiv(n * w, 64)


def growth(n, base=4):
    if n == 0:
        return 0
    return base << ((n - 1) // base).bit_length()


def limits(x):
    n, s, c, h, d, p = (
        x["rows"],
        x["subjects"],
        x["tokens"],
        x["heads"],
        x["labels"],
        x["predicates"],
    )
    j, k, b, q = x["extensions"], x["patches"], x["cap"], x["provisional"]
    if not (
        0 < s <= n
        and 0 < p <= d <= c <= n
        and 0 < q <= h <= c
        and h <= q + k
        and 0 <= k <= min(c, j)
        and j <= n - c
        and 1 <= x["span"] <= s
        and b > 0
        and x["s_range"] >= s - 1
    ):
        raise ValueError("inconsistent grammar census")

    def column(count, width):
        return packed(count, max(0, width).bit_length())

    ids = column(s, x["s_range"] - (s - 1))
    spans = (
        0
        if x["span"] == 1
        else (column(h, s - 1) + column(h, x["span"] - 1) + column(h, max(s, h) - 1))
    )
    offsets = column(h + 1, c - h)
    heads = ids + spans + offsets
    label_offsets = column(d + 1, c - d)
    po = [column(d, x[f"{name}_range"]) for name in ("p", "o")]
    label_order = column(d, d - 1)
    posts = column(c, c - 1)
    w = ceildiv(c, 64)
    marks = 2 * c // 17
    shortcuts = packed(w, 64) + column(w, marks) + column(marks, c - 1)
    image = heads + label_offsets + sum(po) + label_order + posts + shortcuts + 237
    runs = ceildiv(c, b)
    window = max(1, min(2048, (8 << 20) // runs // 24))
    tail = c - b * (runs - 1)
    refills = (runs - 1) * ceildiv(b, window) + ceildiv(tail, window)
    phases = {}
    for reserved in (False, True):

        def count(n, base=4):
            return growth(n, base) if reserved else n

        prep = 24 * count(q) + 16 * count(j)
        # Slice extensions can begin at a non-power-of-two capacity.
        provisional_ids = 8 * s * (2 if reserved else 1)
        placement = 32 * count(k)
        raw = 16 * count(h, q) + 8 * count(h + 1, q + 1)
        labels = sum(8 * count(z // 8) for z in po)
        label_vec = 8 * count(d + 1)
        read_buffers = runs * (24 * window + 128)
        # Planning allowances, excluding allocator retention and page cache.
        staging = 512 * b
        phase = {
            "batches": prep + provisional_ids + staging + 16 * runs,
            "subject_ids": prep + provisional_ids + ids + 48 * b + 16 * runs,
            "patching": prep + placement + ids + raw + 48 * b + 16 * runs,
            "span_links": ids
            + raw
            + placement
            + spans
            + offsets
            + 8 * h
            + 16 * count(min(h, b))
            + 48 * b
            + 16 * runs,
            "merge": heads + placement + labels + posts + label_vec + read_buffers,
            "label_offsets": heads + labels + posts + label_vec + label_offsets,
            "cycles": heads
            + labels
            + posts
            + label_offsets
            + shortcuts
            + 16 * w
            + 8 * marks,
            "catalog": heads
            + labels
            + posts
            + label_offsets
            + shortcuts
            + label_order
            + 32 * count(p),
        }
        phases["capacity" if reserved else "length"] = phase
    return dict(
        phase_bytes=phases,
        input_bytes=24 * x.get("source", n),
        scratch_bytes=24 * c,
        image_ceiling=image,
        runs=runs,
        per_run_window=window * 24,
        merge_refills=refills,
    )


def parse(path):
    return {
        k: int(v)
        for k, v in (field.split("=", 1) for field in path.read_text().split())
    }


def scenarios(path):
    meta, record, _, footer = map(json.loads, path.read_text().splitlines())
    if (
        meta["schema"] != "grid-locality-1"
        or footer["failed"]
        or record["route"] != "carry"
    ):
        raise ValueError("missing streamed reverse control")
    base = record["census"] | record["construction"]
    if not (
        base["rows"] == 10_000_000
        and base["max_degree"] == 20
        and base["subjects"] * 20 == base["rows"]
        and base["cap"] == 65536
        and base["s_range"] == base["o_range"] == 499_999
    ):
        raise ValueError("unexpected 10M degrees or ranges")
    estimate = limits(base)
    if (
        estimate["scratch_bytes"] != base["scratch"]
        or estimate["image_ceiling"] < base["bytes"]
        or estimate["runs"] != base["runs"]
    ):
        raise ValueError("large input or image mismatch")
    yield "10m-control", base
    scaled = {
        **base,
        **{k: base[k] * 10 for k in ("rows", "subjects", "tokens", "heads", "labels")},
    }
    seams = (scaled["subjects"] - 1) // (scaled["cap"] // 20)
    # The true number of seam corrections may change when concatenating.
    # Budget for any 20 matches per cut, and force one head-array growth.
    scaled.update(
        source=scaled["rows"],
        s_range=scaled["subjects"] - 1,
        o_range=scaled["subjects"] - 1,
        provisional=scaled["heads"] - 1,
        extensions=20 * seams,
        patches=20 * seams,
    )
    yield "100m-disjoint", scaled
    n, s = 1_253_567_798, 92_498_623
    stress = dict(
        rows=n,
        subjects=s,
        predicates=8604,
        cap=65536,
        span=1,
        s_range=2**29 - 1,
        p_range=2**29 - 1,
        o_range=2**63 - 1,
        tokens=n,
        heads=s,
        provisional=s,
        patches=0,
        extensions=0,
    )
    for d in (400_000_000, 700_000_000, n):
        yield f"wd-singleton-d{d}", dict(stress, labels=d)
    yield (
        "wd-split",
        dict(
            stress,
            labels=400_000_000,
            tokens=n - s,
            span=2,
            heads=2 * s - 1,
            provisional=2 * s - 1 - 19_200,
            patches=19_200,
            extensions=19_200,
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spo", type=Path, nargs="?")
    parser.add_argument("pos", type=Path, nargs="?")
    parser.add_argument("--scenarios", type=Path)
    args = parser.parse_args()
    if args.scenarios:
        if args.spo or args.pos:
            parser.error("use either census files or scenario inputs")
        keys = (
            "rows",
            "subjects",
            "tokens",
            "heads",
            "labels",
            "predicates",
            "provisional",
            "extensions",
            "patches",
            "span",
            "s_range",
            "p_range",
            "o_range",
            "cap",
        )
        data = {
            tag: dict(inputs={k: x[k] for k in keys}, **limits(x))
            for tag, x in scenarios(args.scenarios)
        }
    elif args.spo and args.pos:
        x, y = parse(args.spo), parse(args.pos)
        if x["rows"] != y["rows"]:
            raise ValueError("different row counts")
        data = limits(x | y)
    else:
        parser.error("supply SPO and POS census files or --scenarios LEDGER")
    print(json.dumps(data, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
