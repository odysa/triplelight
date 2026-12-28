"""Owner-only diagnostic. Keep all raw worker output outside the public packet."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


def unique(items):
    d = dict(items)
    r.require(len(d) == len(items), "duplicate field")
    return d


def events(path):
    with path.open("rb") as f:
        for line in f:
            if line.startswith(b"MECH185 "):
                r.require(line.endswith(b"\n"), "truncated event")
                yield line.decode("ascii").split()[1:]
            else:
                r.require(b"MECH185" not in line, "interleaved event")


def parse(trace, query):
    # The bound pairs must arrive in the generated order. A repeated pair emits no C event.
    n = len(query.demands)
    r.require(next(trace) == ["B", str(n), "0"], "unrecognized input batch or budget")
    seen, roots, branches = set(), set(), []
    totals = Counter()
    for demand in query.demands:
        pair = demand.source, demand.target
        r.require(next(trace) == ["D", *pair], "pair order or orientation")
        if pair in seen:
            branches.append(".")
            continue
        seen.add(pair)
        roots.add(demand.source)
        event = next(trace)
        r.require(event[:5] == ["C", str(int(query.inverse)), query.predicate, demand.source, str(demand.count)],
                  "closure direction, root or cardinality")
        csr, visits, adjacent = event[5:]
        r.require(csr in ("0", "1"), "branch")
        expected = (0, 0) if csr == "1" else (demand.visits, demand.edges)
        r.require((visits, adjacent) == tuple(map(str, expected)), "per-expansion work")
        branches.append("c" if csr == "1" else "s")
        totals.update(calls=1, csr=int(csr), returned=int(event[4]), visits=int(visits), adjacent=int(adjacent),
                      total_visits=demand.visits, total_edges=demand.edges)
    end = next(trace)
    r.require(end == ["E", str(len(query.answers))], "output count")
    totals.update(n=n, budget=0, roots=len(roots), result_rows=int(end[1]), reused=branches.count("."))
    return "".join(branches), tuple(totals[k] for k in r.FIELDS)


def body(data, query):
    obj = json.loads(data, object_pairs_hook=unique)
    r.require(obj["head"]["vars"] == ["slot", "x", "y"], "projection")
    values = obj["results"]["bindings"]
    r.require(values == query.answers, "binding, order, multiplicity or RDF term mismatch")
    return r.fingerprint(values)


def extract(root, queries):
    witness, counters = {}, []
    for api in r.APIS:
        base = root/api
        meta = json.loads((base/"observed.json").read_bytes(), object_pairs_hook=unique)
        r.require(meta["api"] == api and meta["mode"] == "N" and meta["n"] == 948
                  and meta["errors"] == [] and meta["trace"] is None, "session")
        r.require((base/"schedule").read_text().splitlines() == list(queries), "schedule")
        paths = {f"{i}-{s}.json" for s in (0, 1) for i in range(len(queries))}
        r.require({p.name for p in (base/"answers").iterdir()} == paths, "response inventory")
        log = events(base/"stderr")
        for step in (0, 1):
            for i, (key, q) in enumerate(queries.items()):
                path = base/"answers"/f"{i}-{step}.json"
                typed = body(path.read_bytes(), q)
                branches, values = parse(log, q)
                proof = (key, branches, typed)
                r.require(witness.setdefault(key, proof) == proof, "non-identical decision or answer")
                counters.append((key, api, step, *values))
        r.require(next(log, None) is None, "extra diagnostic event")
    route_bytes = r.table(r.WITNESS, witness.values())
    counter_bytes = r.table(r.HEADER, counters)
    computed = r.replay(queries, route_bytes, counter_bytes)
    return {"routes.tsv": route_bytes, "counters.tsv": counter_bytes, "summary.tsv": r.summary(computed)}


def collect(work, workers, root, queries):
    """Use the spelling methods with one stock process per interface."""
    sys.path.insert(0, str(r.HERE.parent / "methods"))
    import design
    import session
    session.B = workers.resolve(strict=True)
    session.STORE = work / "store"
    session.P = work / "spelling"
    session.raw = design.check_workload(work, "spelling")
    design.check_store(work)
    r.require(session.raw == {key: q.answers for key, q in queries.items()}, "workload reference")
    root.mkdir()
    for api in r.APIS:
        meta = session.observe(root/api, api, "N", False, list(queries))
        r.require(not meta["errors"] and meta["n"] == 948, "worker failure")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path, help="private session directory")
    parser.add_argument("out", type=Path, help="fresh projection directory")
    parser.add_argument("--collect", nargs=2, type=Path, metavar=("WORK", "INSTRUMENTED_WORKERS"),
                        help="start new diagnostics in a fresh raw directory")
    a = parser.parse_args()
    os.umask(0o077)
    if not __debug__:
        parser.error("diagnostic requires assertions")
    queries = r.workload()
    if a.collect:
        work, workers = a.collect
        collect(work.resolve(strict=True), workers, a.raw.resolve(), queries)
    projection = extract(a.raw, queries)
    a.out.mkdir()
    for name, data in projection.items():
        (a.out/name).write_bytes(data)
        print(r.digest(data), name)


if __name__ == "__main__":
    main()
