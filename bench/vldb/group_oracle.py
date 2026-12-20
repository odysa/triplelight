#!/usr/bin/env python3
"""Check ordered products for synthetic:grouped-filters without a SPARQL engine."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

if __package__:
    from .run_queries import canonical
    from .workload import grouped_filters
else:
    from run_queries import canonical
    from workload import grouped_filters


def ratio(numerator, denominator):
    """Shortest decimal for this fixture's positive single-precision ratios."""
    encoded = struct.pack(">f", numerator / denominator)
    binary32, = struct.unpack(">f", encoded)
    for digits in range(1, 10):
        text = format(binary32, f".{digits}g")
        if struct.pack(">f", float(text)) == encoded:
            return text if "." in text else text + ".0"
    raise AssertionError("no round trip")


def answers():
    # gen_bsbm emits one review for each product per round. Count the
    # half-open date ranges directly in month space, using integer counts.
    groups = []
    for p in range(80_000):
        months = [1 + (p + 80_005 * r) % 12 for r in range(20)]
        left = months.count(4) + months.count(5)
        right = months.count(2) + months.count(3)
        if left and right:
            groups.append((f"http://bsbm.org/Product{p}", left, right))
    # At these denominators unequal fractions cannot collapse to a float
    # tie. Sort stably on the secondary key first, just as ORDER BY requires.
    suffix = [row for row in groups if row[0].endswith("1")]
    other = [row for row in groups if not row[0].endswith("1")]
    bound = [row for row in groups if min(row[1:]) > 2]

    def ranked(rows, reverse=False):
        return sorted(sorted(rows, reverse=reverse), key=lambda row: -row[1] / row[2])

    def expected(rows):
        bindings = [
            {"product": {"type": "uri", "value": key},
             "ratio": {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#float",
                       "value": ratio(l, r)}}
            for key, l, r in rows
        ]
        result = {"head": {"vars": ["product", "ratio"]}, "results": {"bindings": bindings}}
        return canonical(json.dumps(result), True)

    include = expected(ranked(suffix)[:10])
    exclude = expected(ranked(other)[:10])
    return {
        "both_suffix": include,
        "one_suffix": include,
        "complement": exclude,
        "empty": expected([]),
        "error": exclude,
        "descending": expected(sorted(suffix, reverse=True)[:10]),
        "secondary": expected(ranked(other, reverse=True)[8:28]),
        "bound": expected(ranked(bound)[:10]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    keys = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in grouped_filters()}
    expected = answers()
    for path in args.reports:
        data = json.loads(path.read_text())
        if data["query_sha256"] != keys or data["queries"].keys() != expected.keys():
            raise ValueError(f"{path}: unexpected workload")
        for name, answer in expected.items():
            if data["queries"][name]["answer"] != answer:
                raise ValueError(f"{path}: incorrect ordered answer for {name}")
        print(f"{path}: verified {len(keys)} typed, ordered answers")


if __name__ == "__main__":
    main()
