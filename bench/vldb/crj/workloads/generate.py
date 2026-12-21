#!/usr/bin/env python3
"""Generate a deterministic CRJ graph and independent typed answer checks."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

import fans
import rectangle
from frame_cases import frame_cases, frontier_cases
from posting_cases import assistance, cycles, dependencies, posting_cases, residuals, spokes, tradeoff
from families import ABSENT, EDGE, SIZES, Graph, families, node

sys.path.insert(1, str(Path(__file__).resolve().parents[2]))
from run_queries import canonical
from wdbench.prepare import digest


class Reachable:
    """A complete one-sided fixed point, independent of the tested scheduler."""
    def __init__(self, edges):
        self.outgoing, self.incoming = defaultdict(set), defaultdict(set)
        self.nodes = set()
        for s, t in edges:
            self.nodes.update((s, t))
            self.outgoing[s].add(t)
            self.incoming[t].add(s)

    def check(self, case):
        forward, reverse = self.outgoing, self.incoming
        if case.inverse:
            forward, reverse = reverse, forward
        if not case.known:
            forward, reverse = {}, {}
        results = defaultdict(set)
        blocked = defaultdict(list)
        for s, t in case.pairs:
            blocked[s].append(t)
        for root, demands in blocked.items():
            seen = set()
            if not case.plus and root in self.nodes:
                seen.add(root)
            stack = list(forward.get(root, ()))
            while stack:
                v = stack.pop()
                if v in seen:
                    continue
                seen.add(v)
                stack.extend(forward.get(v, set()) - seen)
            results[root] = seen.intersection(demands)

        answers = [case.binding(i, s, t) for i, (s, t) in enumerate(case.pairs) if t in results[s]]
        if case.control == "order":
            answers.sort(key=lambda row: tuple(row[k] for k in case.variables))
        typed = [{k: {"type": "uri", "value": v} for k, v in row.items()} for row in answers]
        document = json.dumps({"head": {"vars": case.variables}, "results": {"bindings": typed}}).encode()
        targets = {t for _, t in case.pairs}
        return dict(
            typed=canonical(document, False), ordered=canonical(document, True),
            rows=len(case.pairs), sources=len(blocked), targets=len(targets), pairs=len(set(case.pairs)),
            source_degree_sum=sum(len(forward.get(s, ())) for s in blocked),
            target_degree_sum=sum(len(reverse.get(t, ())) for t in targets),
        )


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def generate(folder, split, sizes):
    if not sizes or tuple(n for n in SIZES[split] if n in sizes) != tuple(sizes):
        raise ValueError("use a nonempty ordered subset of the registered sizes for the requested split")
    g = Graph()
    folder.mkdir()
    queries = folder / "queries"
    queries.mkdir()
    if split == "fans":
        controls, extra = fans.write_cases(g, sizes, queries, canonical, digest)
        tests = []
    elif split == "rectangle":
        controls, extra = rectangle.fixtures(g, sizes)
        tests = []
    else:
        controls, extra = [], []
        if split == "cycles":
            tests = [case for n in sizes for case in cycles(g, n)]
        elif split == "dependencies":
            tests = [case for n in sizes for case in dependencies(g, n)]
        elif split == "spokes":
            tests = [case for n in sizes for case in spokes(g, n)]
        elif split == "assistance":
            tests = [case for n in sizes for case in assistance(g, n)]
        elif split == "residuals":
            tests = [case for n in sizes for case in residuals(g, n)]
        elif split == "frames":
            tests = [case for n in sizes for case in frame_cases(g, n)]
        elif split == "frontiers":
            tests = [case for n in sizes for case in frontier_cases(g, n)]
        elif split == "tradeoff":
            tests = [case for n in sizes for case in tradeoff(g, n)]
        elif split in ("postings", "tails"):
            tests = [case for n in sizes for case in posting_cases(g, n, tails=split == "tails")]
        else:
            tests = [case for n in sizes for case in families(g, n)]
    oracle = Reachable(g.edges)
    graph = folder / "graph.nt"
    with graph.open("xb") as out:
        for s, t in sorted(g.edges):
            out.write(f"<{node(s)}> <{EDGE}> <{node(t)}> .\n".encode())
        for s, p, t in extra:
            out.write(f"<{s}> <{p}> <{t}> .\n".encode())
    markers = ({v for s, _, t in extra for v in (s, t)} - {node(v) for v in oracle.nodes}
               if split == "fans" else {t for _, _, t in extra})
    result = dict(format="crj-workloads-v1", split=split, sizes=list(sizes), predicate=EDGE,
                  graph_sha256=digest(graph.read_bytes()), triples=len(g.edges) + len(extra), nodes=len(oracle.nodes) + len(markers), cases=[])
    if split == "fans":
        result["cases"] = controls
    batches = []
    for case in tests:
        name = f"{case.family}-{case.n}"
        request = case.query()
        (queries / (name + ".rq")).write_bytes(request)
        eligible = case.control not in ("anchor", "same")
        record = dict(id=name, family=case.family, n=case.n, query_sha256=digest(request),
                      variables=case.variables, eligible=eligible, plus=case.plus, inverse=case.inverse,
                      predicate_known=case.known, **oracle.check(case))
        if split == "tiny" and eligible and case.known:
            record["oracle_index"] = len(batches)
            batches.append(dict(plus=case.plus, inverse=case.inverse, pairs=case.pairs))
        result["cases"].append(record)
    if split == "rectangle":
        result["iris"] = [node(i) for i in sorted(oracle.nodes)] + sorted(markers | {EDGE, rectangle.LEFT, rectangle.RIGHT})
        for meta, request, expected in rectangle.cases(controls):
            name = f"{meta['family']}-{meta['n']}"
            (queries / (name + ".rq")).write_bytes(request)
            doc = json.dumps({"head": {"vars": meta["variables"]}, "results": {"bindings": expected}}).encode()
            result["cases"].append(dict(id=name, query_sha256=digest(request), **meta,
                                        typed=canonical(doc, False), ordered=canonical(doc, True)))
    if split == "tiny":
        # Synthetic integer labels are not database IDs. The caller must map
        # labels before comparing any actual engine cursor trace.
        result["iris"] = [node(i) for i in range(1, g.next_id)] + [EDGE, ABSENT] + [f"urn:crj:tag{i}" for i in range(8)]
        save(folder / "graph.json", dict(nodes=sorted(oracle.nodes), edges=sorted(g.edges), predicate_known=True))
        with (folder / "batches.jsonl").open("x") as stream:
            for batch in batches:
                print(json.dumps(batch, separators=(",", ":")), file=stream)
    save(folder / "manifest.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--split", choices=SIZES, required=True)
    parser.add_argument("--sizes", nargs="+", type=int, help="ordered subset of registered sizes")
    args = parser.parse_args()
    result = generate(args.output, args.split, args.sizes or SIZES[args.split])
    print(result["graph_sha256"], result["triples"], "triples", len(result["cases"]), "cases")


if __name__ == "__main__":
    main()
