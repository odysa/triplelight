#!/usr/bin/env python3
"""Check the four BI Q3 answers from m000_p01_q3.srj through m003_p01_q3.srj.

python3 bench/weighted_count/check_bsbm.py bsbm10.nt results_directory

Requires the BSBM tools 0.2 N-Triples layout. Reviews are numbered from 1
and each has one reviewFor followed by one dc:date. Other subjects also
have dc:date. The parser is intentionally limited to this generator.
"""

import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re

from generate import DC_DATE, REVIEW_FOR, XSD, check, ratio

QUERIES = Path(__file__).resolve().parents[1] / "profile/v4/queries/bi100"
REVIEW = re.compile(rb"<[^>]+/dataFromRatingSite\d+/Review(\d+)>")
PRODUCT = re.compile(rb"<([^>]+/dataFromProducer\d+/Product\d+)> \.")
DAY = re.compile(rb'"(\d{4}-\d{2}-\d{2})"\^\^<' + re.escape(XSD.encode()) + rb'date> \.')


def reviews(path):
    product_pred = f"<{REVIEW_FOR}>".encode()
    date_pred = f"<{DC_DATE}>".encode()
    pending = None
    number = 1
    with path.open("rb") as stream:
        for line in stream:
            subject, predicate, obj = line.split(maxsplit=2)
            if predicate == product_pred:
                review = REVIEW.fullmatch(subject)
                product = PRODUCT.fullmatch(obj.rstrip())
                if pending or not product or not review or int(review[1]) != number:
                    raise SystemExit(f"Expected one product for review {number}")
                pending = subject, product[1].decode("ascii")
            elif predicate == date_pred and REVIEW.fullmatch(subject):
                value = DAY.fullmatch(obj.rstrip())
                if not pending or pending[0] != subject or not value:
                    raise SystemExit(f"Unexpected review date for {subject!r}")
                yield pending[1], date.fromisoformat(value[1].decode("ascii"))
                pending = None
                number += 1
    if pending or number == 1:
        raise SystemExit("Missing review data")


def windows(name):
    query = (QUERIES / f"{name}_p01_q3.rq").read_text()
    start, end, previous, boundary = map(date.fromisoformat, re.findall(r'"([0-9-]+)"', query))
    if boundary != start or not previous < start < end:
        raise SystemExit(f"Expected two adjacent windows in {name}")
    return previous, start, end


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    queries = {name: windows(name) for name in ("m000", "m001", "m002", "m003")}
    counts = {name: defaultdict(lambda: [0, 0]) for name in queries}
    for product, day in reviews(args.data):
        for name, (previous, start, end) in queries.items():
            if previous <= day < end:
                counts[name][product][int(day < start)] += 1
    for name, groups in counts.items():
        joined = [p for p, pair in groups.items() if all(pair)]
        joined.sort(key=lambda p: (-ratio(groups[p]), p))
        response = json.loads((args.results / f"{name}_p01_q3.srj").read_text())
        check({"counts": groups, "top10": joined[:10]}, response)
        print(f"{name} verified, {len(joined)} products in both windows")


if __name__ == "__main__":
    main()
