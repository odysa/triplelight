"""Replay the fixed compatibility matrix, retaining every nonmatch and an ordered commitment."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import matrix
from ..cardinality import volume_arq, volume_peer, volume_probe
from ..cardinality.capture import canonical
from ..cardinality.volume_packet import typed
from ..rescore import RESULTS
from audit_pack import parse, require
from prepare import digest

PIN = "1ba554af4de31a43a29faa5a82ecaa1e2d04a703f8bc7ee292e2cc354f3bff24"
PLAN = RESULTS / "wd-injection-bounds/matrix/plan.json"


def observe(record, status, body, header):
    answer = record[2]
    if status != "ok":
        require(body is None, "body on failed request")
        return [status, None]
    try:
        response = parse(body)
        names = response["head"]["vars"]
        rows = response["results"]["bindings"]
        require(isinstance(names, list) and len(names) == len(set(names)), "invalid projection")
        require(isinstance(rows, list) and all(isinstance(r, dict) and set(r) <= set(names) for r in rows),
                "extra binding")
        observed = typed(body, False)
        require(header is None or header == observed[0], "inconsistent row header")
    except (ValueError, IndexError, KeyError, TypeError, AttributeError) as err:
        return ["invalid_response", type(err).__name__, digest(body)]
    if observed == typed(canonical(answer), False):
        return ["match", observed]
    return ["different", observed, response]


def tally(frames):
    failures = {}
    statuses, operations, shapes, projections = (Counter() for _ in range(4))
    for label, value in frames.items():
        statuses[value[0]] += 1
        if value[0] != "match":
            _, op, name, projection = label.split("/")
            operations[op] += 1
            shapes[name] += 1
            projections[projection] += 1
            failures[label] = value
    return dict(calls=len(frames), statuses=statuses, failed_operations=operations, failed_shapes=shapes,
                failed_projections=projections, failures=failures, sequence_sha256=digest(canonical(list(frames.items()))))


def archives(summary, items):
    """Recover every per-request receipt, and verify sequence and outcome totals."""
    expected = matrix.expected(items)
    answers = {k: a for k, _, a in expected}
    frames = {k: summary["failures"].get(k, ["match", answer]) for k, _, answer in expected}
    for key, frame in summary["failures"].items():
        require(key in answers and frame[0] != "match", "spurious failure label")
        if frame[0] == "different":
            require(typed(canonical(frame[2]), False) == frame[1] != answers[key], "wrong preserved nonmatch")
    require(tally(frames) == summary, "inconsistent summary")
    return frames


def oxigraph(ox, questions):
    require(ox.__version__ == volume_peer.VERSION, "unexpected external build")
    graph = ox.Store()
    graph.load(input=matrix.GRAPH_BYTES, format=ox.RdfFormat.N_TRIPLES)
    require(sorted((str(t.subject), str(t.predicate), str(t.object)) for t in graph) == sorted(matrix.GRAPH),
            "external model changed the graph")
    for text in questions:
        try:
            body = graph.query(text).serialize(format=ox.QueryResultsFormat.JSON)
        except Exception as exc:
            yield type(exc).__name__, None, None
        else:
            yield "ok", body, None


def run(work, tool=None, release=None, *, embedded=False):
    raw = PLAN.read_bytes()
    require(digest(raw) == PIN and parse(raw) == matrix.manifest(), "changed matrix plan")
    items = matrix.packet()
    questions = [q for _, q, _ in items]
    if tool:
        work.mkdir()
        runtime = volume_arq.compile_memory(tool, work)
        graph = work / "matrix.nt"
        graph.write_bytes(matrix.GRAPH_BYTES)
        methods = {"arq": volume_arq.ask(work, "arq", runtime, graph, len(matrix.GRAPH), questions, model=True)}
        control = dict(version="ARQ 4.3.2", dependency=volume_arq.java.PIN)
    elif release:
        revision, binaries = volume_probe.verified(release)
        env = volume_probe.build(release, work, matrix.GRAPH_BYTES)
        methods = {name: volume_probe.worker_replies(name, release / exe, work, env, len(matrix.GRAPH), questions)
                   for name, exe in volume_probe.MODES.items() if not (embedded and name == "http")}
        control = dict(revision=revision, binaries=binaries, limits=volume_probe.LIMITS)
    else:
        import pyoxigraph as ox
        work.mkdir()
        methods = {"oxigraph": oxigraph(ox, questions)}
        control = dict(version=f"PyOxigraph {ox.__version__}")
    summary = {}
    for name, answers in methods.items():
        frames = {record[0]: observe(record, *reply) for record, reply in zip(items, answers, strict=True)}
        (work / f"{name}-series.json").write_bytes(canonical(frames))
        summary[name] = tally(frames)
        require(archives(summary[name], items) == frames, "reconstruction failure")
    return dict(plan=PIN, controls=control, modes=summary)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("scratch", type=Path)
    options = args.add_mutually_exclusive_group(required=True)
    options.add_argument("--release", type=Path)
    options.add_argument("--embedded", type=Path)
    options.add_argument("--arq", type=Path)
    options.add_argument("--oxigraph", action="store_true")
    config = args.parse_args()
    results = run(config.scratch, config.arq, config.release or config.embedded, embedded=bool(config.embedded))
    print(json.dumps(results, indent=2, sort_keys=True))
