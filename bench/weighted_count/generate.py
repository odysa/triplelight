#!/usr/bin/env python3
"""Synthetic N-Triples for the unmodified BI m002_p01_q3.rq and an independent oracle.

python3 bench/weighted_count/generate.py low low.nt
python3 bench/weighted_count/generate.py low low.nt --check result.srj

The second command checks an ordered SPARQL JSON response against low.expected.json.
No BSBM generator or TripleLight code is used here.
"""

import argparse
from datetime import date, timedelta
import json
from pathlib import Path
from random import Random
import struct

# Reviews, distinct products per review, distinct dates per review, days in pool.
CASES = {
    "low": (500_000, 1, 1, 140),
    "sparse": (500_000, 1, 1, 2_800),
    "fanout": (20_000, 16, 16, 140),
}
REVIEW_FOR = "http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/reviewFor"
DC_DATE = "http://purl.org/dc/elements/1.1/date"
XSD = "http://www.w3.org/2001/XMLSchema#"
PRODUCTS = 50_000


def binary32(number):
    return struct.unpack("!f", struct.pack("!f", number))[0]


def ratio(pair):
    current, previous = pair
    return binary32(binary32(current) / binary32(previous))


def generate(case, path):
    reviews, fanout, dates, days = CASES[case]
    rng = Random(17)
    products = [f"urn:product:{i:05d}" for i in range(PRODUCTS)]
    pool = [(date(2008, 5, 24) - timedelta(days=i + 1)).isoformat() for i in range(days)]
    counts = {product: [0, 0] for product in products}
    matches = [0, 0]
    with path.open("w", encoding="ascii", newline="\n") as nt:
        for i in range(reviews):
            review = f"<urn:review:{i:07d}>"
            # Sample without replacement so every emitted triple is distinct.
            group_keys = rng.sample(products, fanout)
            values = rng.sample(pool, dates)
            for product in group_keys:
                nt.write(f"{review} <{REVIEW_FOR}> <{product}> .\n")
            for value in values:
                nt.write(f'{review} <{DC_DATE}> "{value}"^^<{XSD}date> .\n')
                if "2008-04-26" <= value < "2008-05-24":
                    window = 0
                elif "2008-03-29" <= value < "2008-04-26":
                    window = 1
                else:
                    continue
                matches[window] += 1
                # Enumerate all matching pairs, even when they share a review.
                for product in group_keys:
                    counts[product][window] += 1

    eligible = [p for p in products if all(counts[p])]
    eligible.sort(key=lambda p: (-ratio(counts[p]), p))
    return {
        "case": case,
        "triples": reviews * (fanout + dates),
        "matching_dates": matches,
        "joined_groups": len(eligible),
        "top10": eligible[:10],
        "counts": counts,
    }


def check(expected, response):
    rows = response["results"]["bindings"]
    if sorted(response["head"]["vars"]) != ["product", "ratio"]:
        raise SystemExit("Wrong projected variables")
    if [r["product"]["value"] for r in rows] != expected["top10"]:
        raise SystemExit("Wrong products or order")
    for row in rows:
        product, result = row["product"], row["ratio"]
        key = product["value"]
        if product["type"] != "uri" or result["type"] != "literal" or result["datatype"] != XSD + "float":
            raise SystemExit(f"Wrong RDF types for {key}")
        if binary32(float(result["value"])) != ratio(expected["counts"][key]):
            raise SystemExit(f"Wrong ratio for {key}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("path", type=Path)
    parser.add_argument("--check", type=Path, help="check saved results instead of generating data")
    args = parser.parse_args()
    oracle = args.path.with_suffix(".expected.json")
    if args.check is not None:
        expected = json.loads(oracle.read_text())
        if expected["case"] != args.case:
            raise SystemExit("Oracle and requested case differ")
        check(expected, json.loads(args.check.read_text()))
        print("Answer verified")
    else:
        expected = generate(args.case, args.path)
        oracle.write_text(json.dumps(expected) + "\n")
        print({k: v for k, v in expected.items() if k != "counts"})


if __name__ == "__main__":
    main()
