"""Use the frozen generators and their independent typed fixed-point answers."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from ...run_queries import canonical
from ...wdbench.prepare import digest
from ..oracle.__main__ import check_case
from ..oracle.graph import Graph
from ..workloads.families import Graph as Builder, SIZES, families
from .check import compare, replay

WORKLOADS = Path(__file__).resolve().parents[1] / "workloads"


def manifest(split):
    """Run the original generator in a fresh directory and verify both commitments."""
    pinned = json.loads((WORKLOADS / "registration.json").read_bytes())["splits"][split]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp) / "check"
        subprocess.run([sys.executable, "-B", WORKLOADS / "generate.py", folder, "--split", split],
                       check=True, stdout=subprocess.DEVNULL)
        raw = (folder / "manifest.json").read_bytes()
        if digest(raw) != pinned["manifest_sha256"] or digest((folder / "graph.nt").read_bytes()) != pinned["graph_sha256"]:
            raise ValueError("generated graph or manifest changed")
        return json.loads(raw)


def verify_occurrences(case, answers, expected):
    hits = [case.binding(i, *pair) for i, pair in enumerate(case.pairs) if answers[pair]]
    if case.control == "order":
        hits.sort(key=lambda row: tuple(row[k] for k in case.variables))
    typed = [{k: dict(type="uri", value=v) for k, v in row.items()} for row in hits]
    body = json.dumps(dict(head=dict(vars=case.variables), results=dict(bindings=typed))).encode()
    if canonical(body, False) != expected["typed"] or canonical(body, True) != expected["ordered"]:
        raise ArithmeticError("ordered or typed witness disagreement")


def synthetic(args, solver):
    expected = manifest(args.split)
    builder = Builder()
    cases = [case for n in SIZES[args.split] for case in families(builder, n)]
    graph = Graph({v for edge in builder.edges for v in edge}, list(builder.edges))
    absent = Graph(graph.nodes, [], False)
    for case, row in zip(cases, expected["cases"], strict=True):
        if digest(case.query()) != row["query_sha256"]:
            raise ValueError("unexpected synthetic batch order")
        demands = list(dict.fromkeys(case.pairs))
        for meeting in (False, True):
            result, answers = compare(graph if case.known else absent, demands, case.plus, case.inverse,
                                      meeting, solver=solver, prices=args.prices)
            verify_occurrences(case, answers, row)
            yield dict(id=row["id"], split=args.split, eligible=row["eligible"], typed=row["typed"],
                       ordered=row["ordered"], rows=len(case.pairs), **result)


def fixtures(args, solver):
    data = json.loads(args.graph.read_bytes())
    graph = Graph(data["nodes"], data["edges"], data.get("predicate_known", True))
    absent = Graph(graph.nodes, [], False)
    cases = None
    if args.manifest:
        records = json.loads(args.manifest.read_bytes())["cases"]
        cases = [r for r in records if r["eligible"]]
    size = 0
    with args.trace.open("rb") as source:
        for size, line in enumerate(source, 1):
            obj = json.loads(line)
            if cases is not None:
                if size > len(cases):
                    raise ValueError("unexpected trace")
                check_case(obj, cases[size - 1])
            active = graph if obj["predicate_known"] else absent
            result = replay(active, obj, solver=solver)
            yield dict(index=size - 1, policy=obj["strategy"], trace_sha256=digest(line), **result)
    if not size or (cases is not None and size != len(cases)):
        raise ValueError("missing trace")
