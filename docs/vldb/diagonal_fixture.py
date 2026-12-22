"""Exercise the disk diagonal controls on generated triples with exact typed SELECT bags."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
from pathlib import Path

from . import diagonal_selection as trial, diagonal_score as score
from audit_pack import uint
from factor_compressed_trials import attempt
from factor_diagnostic import encoded, write
from factor_meter import Meter
from factor_panel import build, release
from factor_scope import digest, require
from run import check_body, unique_object
from run_queries import canonical

INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def graph():
    triples = [
        ("a", "p", "a"), ("b", "p", "a"), ("c", "p", "c"), ("d", "p", "a"),
        ("a", "no", "b"), ("b", "no", "a"), ("c", "no", "d"),
        ("b", "only", "z"), ("a", "k", "v"), ("b", "k", "v"), ("a", "j", "w"),
        ("c", "q", "v"), ("c", "q", "w"), ("v", "inv", "b"), ("w", "inv", "b"),
        ("u", "i", "c"), ("v", "i", "c")
    ]
    lines = [f"<urn:{s}> <urn:{p}> <urn:{o}>" for s, p, o in triples]
    lines += [f'<urn:{s}> <urn:n> "{v}"^^<{INTEGER}>' for s, v in (("a", "1"), ("c", "1"), ("c", "01"))]
    lines += ["_:b <urn:blank> _:b", "_:b <urn:out> <urn:v>"]
    return "".join(line + " .\n" for line in lines).encode()


def cases():
    # The two p loops are a and c. Only b satisfies :only or an incoming :inv.
    yield "cycle", "s", "?s :no ?s . ?t :k :v", []
    yield "outgoing", "s", "?s :p ?s . ?s :only ?v . ?t :k :v", []
    yield "outgoing_fixed", "s", "?s :p ?s . ?s :only :z . ?t :k :v", []
    yield "incoming", "s", "?s :p ?s . ?u :inv ?s", []
    yield "incoming_fixed", "s", "?s :p ?s . :v :inv ?s", []
    yield "detached", "s", "?t :k :v . ?t :k ?m . ?t :k :v . ?s :p ?s . ?s :only ?v", []
    # Both companion projections contain a, but their witnesses differ.
    yield "shared_absent", "s", "?s :p ?s . ?s :k ?v . ?s :j ?v", []
    c = dict(s=dict(type="uri", value="urn:c"))
    yield "product", "s", "?s :p ?s . ?s :q ?v . ?t :k :v", [c] * 4
    yield "duplicate", "s", "?s :p ?s . ?s :q ?v . ?s :q ?v . ?t :k :v", [c] * 4
    yield "independent", "s", "?s :p ?s . ?s :q ?v . ?s :q ?w", [c] * 4
    yield "reverse", "s", "?s :p ?s . ?u :i ?s . ?t :k :v", [c] * 4
    numbers = [dict(n=dict(type="literal", datatype=INTEGER, value=str(v))) for v in ("1", "01")]
    yield "lexical", "n", f'?s :p ?s . ?s :n "01"^^<{INTEGER}> . ?s :n ?n', numbers
    yield "blank", "v", "?s :blank ?s . ?s :out ?v", [dict(v=dict(type="uri", value="urn:v"))]
    yield "values", "s", "VALUES ?s { :c :c UNDEF } ?s :p ?s . ?s :q ?v", [c] * 6
    yield "optional", "s a", "?s :q :v OPTIONAL { ?s :no ?s . ?s :j ?a }", [c]
    yield "open_predicate", "s", "?s ?p ?s . ?s :q ?w", [c] * 2


@dataclass(frozen=True)
class Item:
    name: str
    query: bytes
    expected: bytes


def items():
    for name, projection, body, rows in cases():
        names = projection.split()
        query = f"PREFIX : <urn:> SELECT ?{' ?'.join(names)} WHERE {{ {body} }}"
        expected = dict(head=dict(vars=names), results=dict(bindings=rows))
        yield Item(name, query.encode(), encoded(expected))


def compare(body, expected, count):
    if not uint(count):
        return False
    reference = json.loads(expected, object_pairs_hook=unique_object)
    names = set(reference["head"]["vars"])
    result = check_body(body, names, trial.LIMITS["max_rows"], count)
    return result["status"] == "ok" and result["typed"] == canonical(expected, False)


def inspect(path, packet, item, mode):
    row = score.observed_attempt(path, packet, item, mode)
    agreement = "unavailable"
    if row["status"] == "ok" and row["shutdown"] == "complete":
        ok = compare(bytes.fromhex(packet["body"]), item.expected, packet["reply"]["id_rows"])
        agreement = "match" if ok else "mismatch"
    return dict(case=item.name, mode=mode, expected=canonical(item.expected, False),
                status=row["status"], shutdown=row["shutdown"], agreement=agreement,
                route=row["route"], work=row.get("logical"), peak=(row.get("memory") or {}).get("peak_reserved_bytes"))


def exercise(loader, worker, folder):
    folder.mkdir(mode=0o700)
    tool = release(worker, "wdbench-ids", trial.WORKER)
    queries = list(items())
    meter, rows = Meter(), []
    with build(loader, graph()) as (store, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (_, mode, job) in enumerate(trial.order(queries, trial.MODES)):
            target = folder / str(i)
            packet = attempt(worker / "wdbench-ids", store, target, mode, job, meter, pool,
                             source["triples"], trial.settings)
            write(target / "raw.json", packet)
            rows.append(inspect(target, score.read(target / "raw.json"), job, mode))
    require(release(worker, "wdbench-ids", trial.WORKER) == tool)
    return dict(worker=tool, source=source, attempts=rows, answers=Counter(r["agreement"] for r in rows),
                transcript=digest(encoded(rows)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("loader", "worker", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, exercise(args.loader, args.worker, args.private))
