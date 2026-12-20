#!/usr/bin/env python3
"""Compare path result growth and intermediate pressure using two synthetic rings."""
import argparse
import json
from pathlib import Path
import tempfile

if __package__:
    from .path_frontiers import case
    from .path_membership import digest, prepare_store, reaches
    from .path_producers import request, server
else:
    from path_frontiers import case
    from path_membership import digest, prepare_store, reaches
    from path_producers import request, server


GUARDS = {"simple_pairs", "choice_pairs", "sequence_pairs", "source_full"}


def graph(size):
    # The small ring has exits. The large ring never reaches an exit.
    edges = {("a", "exit", "goal"), ("c", "exit", "goal")}
    for ring in [["a", "b", "c"], [f"v{i}" for i in range(size)]]:
        for i, x in enumerate(ring):
            y = ring[(i + 1) % len(ring)]
            edges.add((x, "ring", y))
            edges.add((x, "red", y) if i % 2 == 0 else (y, "blue", x))
            edges.add((x, "first", "m" + x))
            edges.add(("m" + x, "next", y))
            edges.add(("i" + x, "edge", x))
            edges.add(("i" + x, "kind", "item"))
    # A moderate fan-out only touches the ring without exits. Its two
    # orientations can fill a large intermediate before a selective suffix.
    for i in range(min(size, 32)):
        edges.update((f"fan{i}", "fan", f"v{j}") for j in range(size))
    return edges


def links(edges):
    """Derive each step from its own predicates, including the intermediate join."""
    ends = {x: y for x, p, y in edges if p == "next"}
    simple = {(x, y) for x, p, y in edges if p == "ring"}
    choice = {(x, y) for x, p, y in edges if p == "red"} | {(y, x) for x, p, y in edges if p == "blue"}
    pair = {(x, ends[y]) for x, p, y in edges if p == "first"}
    return [("simple", ":ring", simple), ("choice", "(:red|^:blue)", choice),
            ("sequence", "(:first/:next)", pair)]


def before(relation, target, zero):
    return reaches(((x, "step", y) for x, y in relation), "step", target, zero)


def selective(edges):
    """Work backwards from the exit for small answers at either scale."""
    owners = sorted(x for x, p, _ in edges if p == "kind")
    inputs = sorted((x, y) for x, p, y in edges if p == "edge")
    exits = reaches(edges, "exit", "goal", False)
    steps = links(edges)
    ring = steps[0][2]
    domain = {t for s, _, o in edges for t in (s, o)}
    yield case("point", ":a :ring ?x", "x", [("b",)])
    yield case("identity", "?x :absent* ?x", "x", ((x,) for x in domain))
    yield case("domain", "?x :absent* ?y", "xy", ((x, x) for x in domain))
    yield case("cycle", "?x :ring+ ?x", "x", ((x,) for x, _ in ring))
    yield case("bound_pair", "?x :ring ?y . ?x :ring+ ?y", "xy", ring)
    for name, path, relation in steps:
        for repeat, key in [("*", "star"), ("+", "plus")]:
            rows = ((s, t) for t in exits for s in before(relation, t, repeat == "*"))
            yield case(name + "_" + key, f"?s {path}{repeat} ?t . ?t :exit+ :goal", "st", rows)
    passing = [(s, t) for t in exits for s in before(ring, t, True)]
    # Alternatives outside closure have bag semantics, even if the two
    # alternatives happen to describe exactly the same directed edges.
    alt = [*steps[1][2], *ring, *((s, o) for s, p, o in edges if p == "fan"),
           *((o, s) for s, p, o in edges if p == "fan")]
    choice = "?s (:red|^:blue|:fan|^:fan|:ring) ?t"
    yield case("alternatives", choice, "st", alt)
    yield case("alternatives_exit", choice + " . ?t :exit+ :goal", "st",
               ((s, t) for s, t in alt if t in exits))
    positive = [(s, t) for t in exits for s in before(ring, t, False)]
    yield case("alternating_closures", "?s (:ring+|:ring*) ?t . ?t :exit+ :goal", "st",
               positive + passing)
    # Keep every distinct witness even when its variable is projected away.
    triples = [(s, t, u) for t, u in passing for s in before(ring, t, True)]
    yield case("nested", "?s :ring* ?t . ?t :ring* ?u . ?u :exit+ :goal", "stu", triples)
    yield case("hidden", "?s :ring*/:ring*/:exit+ :goal", "s", ((s,) for s, _, _ in triples))
    selected = [(i, x, y) for i, x in inputs for s, y in passing if x == s]
    body = "?i :edge ?s . ?s :ring* ?t . ?t :exit+ :goal"
    yield case("source", body, "ist", selected)
    yield case("source_join", "?i :kind :item . " + body, "ist", selected)
    yield case("source_product", "?j :kind :item . " + body, "ijst",
               ((i, j, s, t) for j in owners for i, s, t in selected))
    for name, path, relation in steps[:2]:
        accepted = before(relation, "a", False)
        rows = ((i, j, s) for j in owners for i, s in inputs if s in accepted)
        yield case(name + "_product", f"?j :kind :item . ?i :edge ?s . ?s {path}+ :a", "ijs", rows)


def broad(edges):
    """Enumerate the full relations only on the reduced graph."""
    for name, path, relation in links(edges):
        values = ((x, y) for y in {b for _, b in relation} for x in before(relation, y, False))
        yield case(name + "_pairs", f"?x {path}+ ?y", "xy", values)
    ring = links(edges)[0][2]
    # The identity is already in each ring's positive closure.
    inputs = [(i, x) for i, p, x in edges if p == "edge"]
    reached = {y: before(ring, y, True) for _, y in ring}
    yield case("source_full", "?i :edge ?x . ?x :ring* ?y", "ixy",
               ((i, x, y) for i, x in inputs for y in reached if x in reached[y]))


def prepare(root, binary, small, size):
    tiny = graph(small)
    prepare_store(root / "small", binary, tiny, [*selective(tiny), *broad(tiny)], size=small)
    large = graph(size)
    prepare_store(root / "pressure", binary, large, selective(large), size=size)


def peak_kib(pid):
    path = Path(f"/proc/{pid}/status")
    if not path.exists():
        return None
    for line in path.read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])
    return None


def check(root, binary, budget):
    small = root / "small"
    small_oracle = json.loads((small / "oracle.json").read_text())
    suites = {}
    for scale in ("small", "pressure"):
        work = root / scale
        oracle = json.loads((work / "oracle.json").read_text())
        if digest(work / "store" / "MANIFEST") != oracle["manifest_sha256"]:
            raise ValueError("store manifest changed")
        if digest(work / "data.nt") != oracle["sha256"]:
            raise ValueError("generated triples changed")
        guards = GUARDS if scale == "pressure" else set()
        if set(oracle["answers"]) != set(small_oracle["query_sha256"]) - guards:
            raise ValueError("unexpected query set")
        queries = {}
        for name, sha in small_oracle["query_sha256"].items():
            path = (small if name in guards else work) / "queries" / f"{name}.rq"
            if digest(path) != sha or oracle["query_sha256"].get(name, sha) != sha:
                raise ValueError(f"query changed: {name}")
            queries[name] = path.read_bytes()

        results = {}
        with tempfile.TemporaryFile() as trace, server(
            binary, work / "store", True, query_memory_mib=budget, plan_log=trace
        ) as (url, pid):
            initial = peak_kib(pid)
            for name, text in queries.items():
                expected = oracle["answers"].get(name)
                result = request(url, text, trace)
                if result["status"] == 200:
                    if expected is None or result["answer"] != expected:
                        raise ValueError(f"{scale}/{name}: incorrect answer or missing pressure refusal")
                else:
                    if scale == "small" or name == "point":
                        raise ValueError(f"{scale}/{name}: required a complete answer")
                    recovery = request(url, queries["point"], trace)
                    if recovery["answer"] != oracle["answers"]["point"]:
                        raise ValueError(f"failed recovery after {name}")
                    result["recovered"] = True
                result["class"] = "output" if expected is None else "checked"
                results[name] = result
            suites[scale] = dict(oracle_sha256=digest(work / "oracle.json"), results=results,
                                 ready_peak_kib=initial, server_peak_kib=peak_kib(pid))
        print(scale, sum(r["status"] == 200 for r in results.values()), "of", len(oracle["answers"]),
              "typed bags,", len(results) - len(oracle["answers"]), "output guards")
    return dict(binary_sha256=digest(binary), suites=suites)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--small", type=int, default=12)
    parser.add_argument("--items", type=int, default=320)
    parser.add_argument("--memory-mib", type=int, default=1)
    parser.add_argument("--require", nargs="+", default=[])
    args = parser.parse_args()
    if not 2 <= args.small < args.items or args.memory_mib < 1:
        parser.error("need 2 <= small < items and a positive budget")
    if (args.items ** 2 + 9) * 16 <= args.memory_mib * 2**20:
        parser.error("increase items until the two-column guards exceed the budget")
    prepare(args.work, args.baseline or args.binary, args.small, args.items)
    report = dict(memory_mib=args.memory_mib, small=args.small, items=args.items, versions={})
    for name, binary in [("A", args.baseline), ("B", args.binary)]:
        if binary:
            print(name)
            report["versions"][name] = check(args.work, binary, args.memory_mib)
            (args.work / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    results = report["versions"]["B"]["suites"]["pressure"]["results"]
    missing = [key for key in args.require if key not in results or results[key]["status"] != 200]
    if missing:
        parser.error(f"missing required pressure answers: {missing}")


if __name__ == "__main__":
    main()
