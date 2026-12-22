"""Re-evaluate peer answer bags using an independent oracle on captured graph exports."""

import argparse
import base64
from collections import Counter, defaultdict
import json
from pathlib import Path

from peers import ENGINES, digest, encoded, require
import peers_audit
import peers_report


LEDGERS = {
    "first": "1c1c84be268b769967af6fb157032df76e45f4020a3bd8f5d06d869c6cedee4d",
    "repair": "ea92ede28918971b25ed692471e05c8651479e41a998bd9a7673468f80f4cb15",
}
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def uris(rows, names):
    """These fixtures project only fully bound IRIs outside counts."""
    result = Counter()
    for row in rows:
        require(row.keys() == set(names), "unbound column")
        terms = tuple(row[name] for name in names)
        require(
            all(t.keys() == {"type", "value"} and t["type"] == "uri" for t in terms),
            "non-IRI",
        )
        result[tuple(t["value"] for t in terms)] += 1
    return result


def positive(edges):
    """Boolean Warshall closure. Only cycles introduce diagonal entries."""
    nodes = {v: i for i, v in enumerate(sorted({k for edge in edges for k in edge}))}
    reach = [0] * len(nodes)
    for s, t in edges:
        reach[nodes[s]] |= 1 << nodes[t]
    for rank, exits in enumerate(reach):
        bit = 1 << rank
        for i, row in enumerate(reach):
            if row & bit:
                reach[i] = row | exits

    def connected(s, t):
        return s in nodes and t in nodes and bool(reach[nodes[s]] & (1 << nodes[t]))

    return connected


def evaluate(facts):
    """Evaluate all five fixed query patterns from the exposed default graph."""
    index, deg = defaultdict(set), Counter()
    edges = set()
    for s, p, o in facts:
        index[p, o].add(s)
        deg[s, p] += 1
        if p == "urn:edge":
            edges.add((s, o))
    sources = (
        index["urn:a", "urn:A"] & index["urn:b", "urn:B"] & index["urn:c", "urn:C"]
    )
    targets = index["urn:d", "urn:D"]
    connected = positive(edges)
    pairs = {(s, t) for s in sources for t in targets if connected(s, t)}
    inverse = {(s, t) for s in sources for t in targets if s == t or connected(t, s)}
    factors = {(s, t): deg[s, "urn:left"] * deg[t, "urn:right"] for s, t in pairs}
    return {
        "path": Counter(pairs),
        "inverse": Counter(inverse),
        "weighted": +Counter(factors),
        "intersection": Counter((s,) for s in sources),
        "star": +Counter(
            {(s,): deg[s, "urn:left"] * deg[s, "urn:star"] for s in sources}
        ),
    }


def decode(body, query):
    rows = json.loads(body)["results"]["bindings"]
    if query == "graph":
        triples = uris(rows, ("s", "p", "o"))
        require(len(triples) == len(rows), "graph probe contains duplicates")
        return frozenset(triples)
    if query.endswith("-count"):
        require(len(rows) == 1 and rows[0].keys() == {"count"}, "expected one count")
        return rows[0]["count"]
    return uris(rows, ("s",) if query == "intersection-select" else ("s", "t"))


def compare(query, actual, expected):
    if query.endswith("-count"):
        count = str(sum(expected.values()))
        if actual == {"type": "literal", "datatype": INTEGER, "value": count}:
            return "ok", None
        return (
            "count_representation" if actual.get("value") == count else "mismatch"
        ), dict(expected=count, observed=actual)
    if actual == expected:
        return "ok", None
    missing = expected.keys() - actual.keys()
    return "mismatch", dict(
        distinct_expected=len(expected),
        distinct_observed=len(actual),
        missing=len(missing),
        unexpected=len(actual.keys() - expected.keys()),
        missing_diagonal=sum(len(k) == 2 and k[0] == k[1] for k in missing),
        observed=sum(actual.values()),
        expected=sum(expected.values()),
        excess=sum((actual - expected).values()),
        deficit=sum((expected - actual).values()),
        doubles_every_binding=bool(expected) and actual == expected + expected,
    )


def cross_check(job):
    """Keep failures outside the scored set and record every distinct discrepancy."""
    wires, facts, models = {}, {}, {}
    checks, excluded, counts = Counter(), Counter(), Counter()
    details = defaultdict(dict)
    graph_probes = set()
    for row in job["samples"]:
        fam, arm = job["plan"]["schedule"][row["index"]]
        if row["status"] not in peers_audit.BAGS:
            excluded[row["status"]] += 1
            continue
        query, key = row["id"], row["wire_sha256"]
        if (query, key) not in wires:
            raw = peers_audit.decompress(
                base64.b64decode(job["answers"][key], validate=True)
            )
            require(digest(raw) == key, "wire identity")
            wires[query, key] = decode(raw, query)
        actual = wires[query, key]
        if query == "graph":
            if fam not in models:
                facts[fam], models[fam] = actual, evaluate(actual)
            require(
                row["status"] == "ok" and facts[fam] == actual, "graph disagreement"
            )
            graph_probes.add(row["index"])
            continue
        require(row["index"] in graph_probes, "answer before successful graph probe")
        verdict, detail = compare(query, actual, models[fam][query.split("-")[0]])
        require(verdict == row["status"], "different answer classification")
        checks[verdict] += 1
        if detail is not None:
            label = "/".join((arm, fam, query))
            token = digest(encoded(detail))
            details[label][token] = detail
            counts[label, token] += 1
    require(
        len(graph_probes) + sum(checks.values()) + sum(excluded.values())
        == len(job["samples"]),
        "missing probe or query",
    )
    return dict(
        graph_probes=len(graph_probes),
        graphs={k: len(v) for k, v in facts.items()},
        queries=checks,
        excluded=excluded,
        differences={
            k: [dict(d, samples=counts[k, t]) for t, d in sorted(variants.items())]
            for k, variants in details.items()
        },
    )


def matched(job):
    """Calculate service rates on the exact same queries across all six engines."""
    cells, by_arm = {}, defaultdict(list)
    for r in job["samples"]:
        family, arm = job["plan"]["schedule"][r["index"]]
        by_arm[arm].append((family, r))
    for arm in ENGINES:
        starts = [s for s in job["starts"] if s["arm"] == arm]
        _, medians = peers_report.observed(starts, by_arm[arm])
        cells[arm] = medians.keys()
    common = set.intersection(*(set(v) for v in cells.values()))
    service = {}
    for arm in ENGINES:
        ns = [
            r["ns"]
            for fam, r in by_arm[arm]
            if r["iteration"] > 0 and (fam, r["id"]) in common
        ]
        require(len(ns) == 6 * len(common), "incomplete matched set")
        service[arm] = peers_report.rate(ns)
    return dict(keys=sorted("/".join(k) for k in common), service=service)


def study(folder):
    result, controls = {}, None
    for name, sha in LEDGERS.items():
        root = folder / name
        ledger = root / "ledger.json.gz"
        require(digest(ledger.read_bytes()) == sha, "changed capture")
        job = peers_audit.load(ledger)
        primary = peers_report.report(job)
        require(
            encoded(primary) == (root / "report.json").read_bytes(), "changed report"
        )
        plan = job["plan"]
        paired = {
            k: plan[k]
            for k in (
                "arch",
                "boot_sha256",
                "cpus",
                "graphs",
                "kernel",
                "policy",
                "releases",
                "schedule",
                "split",
                "size",
                "threads",
            )
        }
        require(controls is None or controls == paired, "changed study controls")
        controls = paired
        aligned = matched(job)
        require(
            len(aligned["keys"]) == primary["all_six_cases"], "different common support"
        )
        result[name] = dict(ledger=sha, answers=cross_check(job), common=aligned)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(encoded(study(parser.parse_args().folder)).decode(), end="")
