#!/usr/bin/env python3
"""Generate deterministic subject-star queries and check modes.py reports.

Use the synthetic watdiv.nt produced by workload.py. Run from the repository root.

    python3 bench/vldb/degree.py "$work/stars"
    python3 bench/vldb/modes.py "$work/stars" "$work/base" "$work/ids.json" --modes ids
    python3 bench/vldb/degree.py "$work/stars" --check "$work/ids.json"

For the generated graph pass --watdiv /path/to/watdiv-sf100.nt on both
commands. Its independent check deduplicates generated N-Triples by edge
and multiplies the six observed degrees at each surviving center.

Pass --release and --baseline to modes.py for ABBA. Other modes use the same
oracle. Only C3 and DISTINCT return center rows. Extra joins use scalar counts
to avoid expanding repeated or high-degree leaves into a large result.
"""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

from run_queries import canonical, load_queries
from workload import SUITES

USERS = 500_000
WSDBM = "http://db.uwaterloo.ca/~galuc/wsdbm/"


def suite():
    [(_, bag)] = SUITES["watdiv"][1]
    if any(bag.count(token) != 1 for token in ("SELECT ?v0", "sorg:location ?v5", "}")):
        raise ValueError("C3 template changed, review the count variants before generating")
    count = bag.replace("SELECT ?v0", "SELECT (COUNT(*) AS ?n)")
    return {
        "01-bag": bag,
        "02-distinct": bag.replace("SELECT ?v0", "SELECT DISTINCT ?v0"),
        "03-count": count,
        "04-count-distinct": count.replace("COUNT(*)", "COUNT(DISTINCT ?v0)"),
        "05-repeated": count.replace("}", "    ?v0 wsdbm:likes ?v7 .\n                }"),
        "06-sparse": count.replace("sorg:location ?v5", "sorg:location wsdbm:City0"),
        "07-disjoint": count.replace("}", "    ?v7 wsdbm:subscribes ?v0 .\n                }"),
    }


def integer(value):
    cell = {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer",
            "value": str(value)}
    result = {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": cell}]}}
    return canonical(json.dumps(result), False)


def oracle():
    # Reproduce canonical's unordered typed digest without holding the full JSON.
    # URI prefixes are identical, so decimal suffix order is JSON row order.
    bag = hashlib.sha256(json.dumps(["v0"]).encode())
    distinct = bag.copy()
    total = repeated = sparse = 0
    for suffix in sorted(map(str, range(USERS))):
        i = int(suffix)
        # gen_watdiv gives every user one of each C3 edge, then an extra
        # like every third user and friend every fourth (including user 0).
        # The two friends differ since 6*i + 2 is 2 mod 4 on these users,
        # while USERS is divisible by four. Liked products differ by one mod 50,000.
        likes = 1 + (i % 3 == 0)
        multiplicity = likes * (1 + (i % 4 == 0))
        total += multiplicity
        repeated += multiplicity * likes  # two independent likes variables
        if i % 500 == 0:  # exactly the users located in City0
            sparse += multiplicity
        center = {"type": "uri", "value": WSDBM + "User" + suffix}
        row = b"\n" + json.dumps([center], sort_keys=True, separators=(",", ":")).encode()
        bag.update(row * multiplicity)
        distinct.update(row)
    print(f"bag {total}, distinct {USERS}, repeated {repeated}, sparse {sparse}, disjoint 0")
    return {
        "01-bag": [total, bag.hexdigest()],
        "02-distinct": [USERS, distinct.hexdigest()],
        "03-count": integer(total),
        "04-count-distinct": integer(USERS),
        "05-repeated": integer(repeated),
        "06-sparse": integer(sparse),
        "07-disjoint": integer(0),  # only Websites are objects of subscribes
    }


def generated_suite():
    bag = (Path(__file__).resolve().parents[1] / "watdiv/C3.rq").read_text()
    if bag.count("SELECT ?v0") != 1 or bag.count("}") != 1:
        raise ValueError("review the generated WatDiv C3 projection")
    count = bag.replace("SELECT ?v0", "SELECT (COUNT(*) AS ?n)")
    return {
        "01-bag": bag,
        "02-distinct": bag.replace("SELECT ?v0", "SELECT DISTINCT ?v0"),
        "03-count": count,
        "04-count-distinct": count.replace("COUNT(*)", "COUNT(DISTINCT ?v0)"),
        "05-repeated": count.replace("}", f"    ?v0 <{WSDBM}likes> ?again .\n}}"),
    }


def generated_oracle(nt):
    """Independent degree product on WatDiv v0.6's tab-delimited, canonical terms."""
    predicates = re.findall(rb"\?v0\s+(<[^>]+>)\s+\?v\d+\s*\.", generated_suite()["01-bag"].encode())
    likes = f"<{WSDBM}likes>".encode()
    if len(set(predicates)) != 6 or likes not in predicates:
        raise ValueError("review the six generated WatDiv C3 predicates")
    # Intersect single-subject predicates first to avoid keeping millions
    # of friend edges for centers that cannot qualify. Duplicates are RDF
    # graph duplicates, not distinct solutions to this triple pattern.
    subjects = None
    rare = [p for p in predicates if p not in (likes, f"<{WSDBM}friendOf>".encode())]
    for predicate in rare:
        token = b"\t" + predicate + b"\t"
        with nt.open("rb") as data:
            seen = {line.partition(b"\t")[0] for line in data if token in line}
        if not seen:
            raise ValueError("missing predicate or unexpected generator format")
        subjects = seen if subjects is None else subjects & seen
    edges = {s: {p: set() for p in predicates} for s in subjects}
    with nt.open("rb") as data:
        for line in data:
            s, _, rest = line.partition(b"\t")
            if s in edges:
                p, _, o = rest.partition(b"\t")
                if p in edges[s]:
                    edges[s][p].add(o.rstrip())
    bag = hashlib.sha256(json.dumps(["v0"]).encode())
    distinct = bag.copy()
    total = centers = repeated = 0
    rows = []
    for s, terms in edges.items():
        copies = math.prod(map(len, terms.values()))
        if not copies:
            continue
        if not re.fullmatch(rb"<http://db\.uwaterloo\.ca/~galuc/wsdbm/User\d+>", s):
            raise ValueError("unexpected center")
        centers += 1
        total += copies
        repeated += copies * len(terms[likes])
        value = [{"type": "uri", "value": s[1:-1].decode()}]
        row = b"\n" + json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        rows.append((row, copies))
    for row, copies in sorted(rows):
        distinct.update(row)
        for _ in range(copies):
            bag.update(row)
    print(f"bag {total}, distinct {centers}, repeated {repeated}")
    return {
        "01-bag": [total, bag.hexdigest()],
        "02-distinct": [centers, distinct.hexdigest()],
        "03-count": integer(total),
        "04-count-distinct": integer(centers),
        "05-repeated": integer(repeated),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("directory", type=Path, help="new or empty .rq directory, or generated suite for --check")
    parser.add_argument("--check", type=Path, nargs="+", metavar="REPORT", help="verify existing modes.py reports")
    parser.add_argument("--watdiv", type=Path, metavar="INPUT",
                        help="use bench/watdiv/C3.rq and check against generated WatDiv v0.6 N-Triples")
    args = parser.parse_args()
    queries = generated_suite() if args.watdiv else suite()
    if not args.check:
        if args.directory.exists() and (not args.directory.is_dir() or any(args.directory.iterdir())):
            parser.error("choose a new or empty directory for generation")
        args.directory.mkdir(parents=True, exist_ok=True)
        for name, query in queries.items():
            with (args.directory / (name + ".rq")).open("x") as out:
                out.write(query)
        return

    if dict(load_queries(str(args.directory))) != queries:
        parser.error("directory does not match the generated star suite")
    hashes = {name: hashlib.sha256(q.encode()).hexdigest() for name, q in queries.items()}
    expected = generated_oracle(args.watdiv) if args.watdiv else oracle()
    for path in args.check:
        report = json.loads(path.read_text())
        if report["query_sha256"] != hashes or report["queries"].keys() != expected.keys():
            parser.error(f"{path} has a different query set or text")
        for name, answer in expected.items():
            actual = report["queries"][name]["answer"]
            if actual != answer:
                raise SystemExit(f"{path} {name} expected {answer}, got {actual}")
        print(f"{path} matched all {len(expected)} typed answers")


if __name__ == "__main__":
    main()
