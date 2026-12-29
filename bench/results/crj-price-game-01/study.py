"""Reconstruct a frozen, private WDBench input. Emit aggregate certificates only."""

from argparse import ArgumentParser
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from bench.vldb.crj.postings.wdbench import (
    _evidence,
    cohort,
    reference,
    digest,
    demand_identity,
    open_relation,
)
from bench.vldb.crj.prefixes.flow import Checked
from game import robust, check
from inspect_price import Inspector
from audit_price import verify


@contextmanager
def session(args, number, model):
    key = f"c2rpqs/{number}"
    group = "expanded" if number == 143 else "original"
    path = args.traces / group / f"{model}.trace"
    ref = reference()
    old = _evidence(group)[key, model]
    check(
        old["status"] == "ok" and not old["trace_omitted"] and old["typed"] == ref["answers"][key],
        "typed reference mismatch",
    )
    (case,) = (c for c in cohort(args.queries, args.store, group) if c.key == key)
    ((iri, op),) = set(re.findall(rb"<([^<>]+/(?:P279|P361))>\)([+*])", case.query))
    with path.open("rb") as fh:
        for raw in fh:
            if digest(raw) == old["trace_sha256"]:
                break
        else:
            raise ValueError(f"missing exact trace for {key} {model}")
    obj = json.loads(raw)
    check(obj["strategy"] == model and demand_identity(obj) == old["demand_sha256"], "wrong pivot batch")
    check(obj["plus"] == (op == b"+") and not obj["inverse"], "unexpected predicate or direction")
    with open_relation(args.reader, args.store, ref["expected_triples"], iri.decode()) as graph:
        yield graph, obj, old, Checked(args.flow) if args.flow else None


def one(args, number, model):
    key = f"c2rpqs/{number}"
    units = HERE.parent / "crj-posting-oracle/wdbench.jsonl"
    (item,) = (
        r for r in map(json.loads, units.read_bytes().splitlines()) if (r["id"], r["model"]) == (key, model)
    )
    with session(args, number, model) as (graph, obj, old, flow):
        check(
            old["trace_sha256"] == item["trace_sha256"] and old["demand_sha256"] == item["demand_sha256"],
            "trace or demand mismatch",
        )
        check(
            item["bound"]["exact"] and old["bound"]["exact"] and old["bound"]["lower"] == item["prefix_opt"],
            "reference mismatch",
        )
        roots = max(item["sources"], item["targets"])
        inspector = Inspector(graph, obj, old, flow)
        seen = {}

        def oracle(weights):
            if weights not in seen:
                seen[weights] = inspector(weights)
            return seen[weights]

        endpoint = robust(oracle, roots, all_caps=False)
        general = robust(oracle, roots, all_caps=True)
        for result in (endpoint, general):
            del result["calls"], result["floors"]
        record = dict(
            id=key,
            model=model,
            trace=item["trace_sha256"],
            demand=item["demand_sha256"],
            events=item["prefix_opt"],
            items=item["bound"]["lower"],
            roots=roots,
            initial=inspector.initial,
            extra=inspector.extra,
            probes=inspector.probes,
            pages=graph.pages,
            cuts=inspector.work,
            endpoints=endpoint,
            concave=general,
        )
        check(verify(record, scalar=True) <= verify(record, scalar=False), "incompatible games")
        return record


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("reader", "queries", "store", "traces"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--flow", type=Path, help="Optional compiled prefixes/flow.rs helper")
    parser.add_argument("cases", nargs="*", help="e.g. 133-meeting. Default runs all twenty cases.")
    args = parser.parse_args()
    all_cases = {f"{key.split('/')[1]}-{m}" for key in reference()["answers"] for m in ("paired", "meeting")}
    if set(args.cases) - all_cases or len(set(args.cases)) != len(args.cases):
        parser.error("expected unique cases in the frozen roster")
    for spec in args.cases or sorted(all_cases):
        n, model = spec.split("-")
        print(json.dumps(one(args, int(n), model), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
