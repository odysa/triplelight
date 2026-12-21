#!/usr/bin/env python3
"""Compute independent answer bags from the seven fixed synthetic data equations.

No engine, SPARQL parser, store, input term dictionary or reference answers
are involved. Use the byte spelling of the layout protocol to commit the
derived rows. In particular a hash includes duplicates and variable names.
"""
from collections import Counter
from hashlib import sha256
import json
from struct import pack, unpack


def iri(text):
    return f'{{"type":"uri","value":"{text}"}}'.encode()


def number(kind, text):
    return (f'{{"datatype":"http://www.w3.org/2001/XMLSchema#{kind}",'
            f'"type":"literal","value":"{text}"}}').encode()


def signature(names, rows):
    """Accept column-sorted terms in query order, or in byte order for bags."""
    digest = sha256(json.dumps(names).encode())
    count = 0
    for count, row in enumerate(rows, 1):
        digest.update(b"\n[" + b",".join(row) + b"]")
    return [count, digest.hexdigest()]


def watdiv():
    # The six patterns share one key. Two have variable fanout. A
    # duplicate friend edge would still appear only once in the graph.
    for i in sorted(range(500_000), key=str):
        likes = 1 + (i % 3 == 0)
        friends = {(7*i + 1) % 500_000}
        if i % 4 == 0:
            friends.add((13*i + 3) % 500_000)
        user = iri(f"http://db.uwaterloo.ca/~galuc/wsdbm/User{i}")
        for _ in range(likes * len(friends)):
            yield [user]


def campus(u):
    return f"http://www.Department{u % 20}.University{u}.edu"


def students(triangle):
    # Student i's second course (2f+3) is outside f's pair of taught
    # courses even after wrap. Each student contributes exactly once.
    # Order the projected rows by their unique first variable.
    for u in sorted(range(100), key=campus):
        university = campus(u)
        for i in sorted(range(u, 1_200_000, 100), key=str):
            row = [iri(f"{university}/Student{i}")]
            if triangle:
                faculty = i % 24_000
                row.append(iri(f"{university}/Faculty{faculty}"))
                row.append(iri(f"{university}/Course{2*faculty + i % 2}"))
            yield row


def departments():
    # The score has period 1000. Each campus has 12,000 students
    # and takes each of ten residue classes equally often.
    for u in sorted(range(100), key=campus)[:10]:
        score = sum((37*i) % 1000 for i in range(u, 1000, 100))
        yield [number("decimal", f"{score / 10:.1f}"), iri(campus(u)), number("integer", 12000)]


def binary32(value):
    return unpack("<f", pack("<f", value))[0]


def single(value):
    """Shortest fixed decimal round-tripping these small positive floats."""
    v = binary32(value)
    for d in range(1, 10):
        text = f"{v:.{d}f}"
        if binary32(float(text)) == v:
            return number("float", text)
    raise ValueError("unexpected range")


def review_counts():
    counts = Counter()
    for p in range(80_000):
        # Producer and reviewer countries cycle through ten positions
        # with the US first. Each product gets exactly twenty reviews.
        if (7*p + 1) % 10 == 0:
            for j in range(20):
                if (13*p + j) % 10 == 0:
                    counts[f"http://bsbm.org/ProductType{p // 1000}"] += 1
    for name in sorted(counts, key=lambda x: (-counts[x], x))[:10]:
        yield [iri(name), number("integer", counts[name])]


def review_ratios():
    # Evaluating a 12-product period suffices. The two windows use
    # month indices 3,4 and 1,2, with January numbered zero.
    ratios = {}
    for offset in range(12):
        months = Counter((offset + 80_005*j) % 12 for j in range(20))
        ratios[offset] = binary32((months[3] + months[4]) / (months[1] + months[2]))
    for p in sorted(range(80_000), key=lambda x: (-ratios[x % 12], str(x)))[:10]:
        yield [iri(f"http://bsbm.org/Product{p}"), single(ratios[p % 12])]


def offer_means():
    # Only the first thousand products have type 0. Every feature
    # occurs at least once there because the first feature is p mod 40.
    values = {}
    for f in range(40):
        prices = []
        for p in range(1000):
            if f not in {p % 40, (7*p + 3) % 40, (13*p + 11) % 40}:
                prices.extend(50 + (31*(p + 80_000*j)) % 950 for j in range(10))
        # Every input is integral and every positive partial sum is
        # below 2**24. Only the final division needs binary32 rounding.
        values[f] = binary32(sum(prices) / len(prices))
    for f in sorted(values, key=lambda x: (-values[x], str(x)))[:10]:
        yield [single(values[f]), iri(f"http://bsbm.org/Feature{f}")]


def expected():
    return {
        "watdiv_c3_star_center": signature(["v0"], watdiv()),
        "lubm_q9_triangle_wcoj": signature(["x", "y", "z"], students(True)),
        "lubm_q14_large_scan": signature(["x"], students(False)),
        "lubm_agg_dept_score": signature(["avg", "dept", "n"], departments()),
        "bi_q1_factorized_tree": signature(["productType", "reviewCount"], review_counts()),
        "bi_q3_shared_ranges": signature(["product", "ratio"], review_ratios()),
        "bi_q4_expr_not_exists": signature(["avgPrice", "feature"], offer_means()),
    }


if __name__ == "__main__":
    print(json.dumps(expected(), indent=2))
