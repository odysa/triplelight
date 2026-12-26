#!/usr/bin/env python3
"""Independent arithmetic check for generated BI Q4. Never changes a strict verdict."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from struct import Struct

BINARY = Struct("<f")


def f32(x):
    return BINARY.unpack(BINARY.pack(x))[0]


def sums(scale):
    # Each offer's price is an integer USD amount written with two zeros.
    # This simulation needs no TripleLight result rows or index node IDs.
    n = 80_000 * scale
    precise = defaultdict(int)
    single = defaultdict(float)
    counts = defaultdict(int)
    for base in range(0, n, 80_000):
        for product in range(base, base + 1000):
            forbidden = {product % 40, (product * 7 + 3) % 40, (product * 13 + 11) % 40}
            offers = [50 + (i * 31) % 950 for i in range(product, 10 * n, n)]
            for key in range(40):
                if key in forbidden:
                    continue
                precise[key] += sum(offers)
                counts[key] += len(offers)
                acc = single[key]
                for amount in offers:
                    acc = f32(acc + amount)
                single[key] = acc
    return {k: dict(count=counts[k], exact_sum=precise[k], sequential_sum=int(single[k]),
                    once=f32(precise[k] / counts[k]), each=f32(single[k] / counts[k]))
            for k in sorted(precise)}


def matches(body, values, method):
    """Check the reported *binary32* values and ordered group IRIs, not lexical equivalence."""
    actual = json.loads(body)["results"]["bindings"]
    keys = sorted(values, key=lambda k: (-values[k][method], str(k)))[:10]
    if len(actual) != len(keys):
        return False
    for row, key in zip(actual, keys):
        expected = {"type": "uri", "value": f"http://bsbm.org/Feature{key}"}
        price = row["avgPrice"]
        if (row["feature"] != expected or price.get("type") != "literal"
                or price.get("datatype") != "http://www.w3.org/2001/XMLSchema#float"
                or f32(float(price["value"])) != values[key][method]):
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scale", type=int)
    parser.add_argument("answers", type=Path, nargs="+")
    args = parser.parse_args()
    if args.scale not in (1, 11):
        parser.error("use the recorded generator scales 1 or 11")
    values = sums(args.scale)
    print(json.dumps(dict(groups=values, checks=[
        {m: matches(p.read_bytes(), values, m) for m in ("once", "each")} for p in args.answers
    ]), indent=2))


if __name__ == "__main__":
    main()
