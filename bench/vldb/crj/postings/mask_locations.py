"""Entire excess-location frontier for two sizes, using closed-form signed ranks."""
import argparse
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess

from . import linked_dispatch as linked, mask_capture, mask_model
from .sign_capture import CAP, digest, source
from .sign_cases import fixture, signatures
from .sign_report import is_count

ARMS = ("certified", "mask-prefix", "mask-budget", "mask-interleave")
SIZES = (4, 32)
DIRECTORY = mask_capture.DIRECTORY
COUNT = ("rows", "pairs", "retained_rows", "complement", "marked_rows", "marked_labels",
         "indexed_labels", "selected_labels", "index_words", "weight_labels",
         "weight_lower_no", "weight_lower_yes", "replay_bytes")
COMMON = ("events", "edges", "seeks", "rounds", "peak_bytes")


@dataclass(frozen=True)
class Panel:
    directory: Path
    revision: str
    policies: dict
    sizes: tuple
    signed: Callable
    predict: Callable

    @property
    def registration(self):
        return self.directory / "location-forecast.json"

    def locations(self):
        for m in self.sizes:
            for i in range(32*m):
                if i % 32 not in (0, 31):
                    yield f"{m}-{i}", m, i

    def cases(self):
        return {key: self.signed(m, i) for key, m, i in self.locations()}


def ranks(m, i):
    """Predict probe and sign-word costs without simulating the replay algorithm."""
    d = 32*m
    p, q = 31*m//2, 29*m//2
    excess = 4*m//3+1
    n = d+excess
    # One-based group and label position, excluding the known first position.
    g, offset = i//32+1, i % 32
    before = 15*(g-1)+min(g-1, m//2)
    width = 15+int(g <= m//2)
    negative_before = 30*(g-1)-before
    positive = offset <= width
    pos_rank = before+offset
    neg_rank = negative_before+offset-width
    yes = p+excess if positive else p
    mark = d-p if positive else p
    counts = [n, d, yes, positive, mark, mark, d, mark, m, d, n-yes, yes, 0]

    low = d+2*((n+31)//32)+4*p
    credit = 114*low//565-4*m-q
    if not 0 < credit < p-q:
        raise ValueError("expected a binding cap")
    # Full positive ranks through word b. All groups contain both classes.
    end = [15*b+min(b, m//2) for b in range(m+1)]
    trial = max(min(end[b], credit-b) for b in range(m+1))
    trial_words = next(b for b in range(m+1) if end[b] >= trial)
    old = [pos_rank, g] if positive else [p, m]
    smaller = [q, m] if positive else [neg_rank, g]
    limited = old if positive and pos_rank <= trial else [smaller[0]+trial, smaller[1]+trial_words]
    if not positive:
        combined = [neg_rank+min(credit, end[g]), g]
    elif pos_rank <= credit:
        combined = [pos_rank+negative_before, g]
    else:
        combined = [q+credit, m]
    return counts, [old, smaller, limited, combined]


ORIGINAL = Panel(DIRECTORY, mask_capture.REVISION, {a: mask_capture.POLICIES[a] for a in ARMS},
                 SIZES, mask_model.obstruction, ranks)


def forecast(panel=ORIGINAL):
    values = {key: panel.predict(m, i) for key, m, i in panel.locations()}
    return dict(
        revision=panel.revision, arms=list(panel.policies), placements=len(values), attempts=len(values)*len(panel.policies),
        counts=list(COUNT), common=list(COMMON), probes=["weight_reads", "weight_chunks"],
        expected_sha256=digest(json.dumps(values, sort_keys=True, separators=(",", ":")).encode()),
        groups={str(m): frontier(panel, [values[k][1] for k, size, _ in panel.locations() if size == m])
                for m in panel.sizes},
    )


def frontier(panel, records):
    results = {}
    for i, arm in enumerate(panel.policies):
        losses = [sum(probes[i])-sum(probes[0]) for probes in records]
        comparisons = Counter("lower" if x < 0 else "higher" if x > 0 else "same" for x in losses)
        results[arm] = dict(max_regret=max(losses), min_regret=min(losses),
                            sum_difference=sum(losses), comparisons=comparisons)
    return results


def capture(panel, args):
    linked.setup()
    if json.loads(panel.registration.read_bytes()) != forecast(panel):
        raise ValueError("expected placement counts changed")
    graph, pool = fixture(panel.cases())
    args.private.mkdir(mode=0o700)
    graph_path = args.private / "source.nt"
    graph_path.write_bytes(graph)
    args.store = args.private / "store"
    subprocess.run([args.builder, "build-disk", graph_path, args.store, "--build-external"], check=True)
    header = source(graph, pool, args.revision)
    header.update(builder_sha256=digest(args.builder.read_bytes()), forecast_sha256=digest(panel.registration.read_bytes()))
    with (args.private / "source.json").open("x") as out:
        print(json.dumps(header, sort_keys=True), file=out)
    args.private = args.private / "workers"
    linked.capture(args, pool, graph.count(b"\n"),
                   [(policy, CAP, list(pool)) for policy in panel.policies.values()], frame_order=True)


def unwrap(policy, sample, budget):
    row = {key: sample[key] for key in ("id", "status", "start")}
    row.update(reservation=budget["peak_reserved_bytes"])
    if sample["status"] != "ok":
        return row, None
    stage, = sample["batches"]
    if (stage["strategy"] != policy or stage["eligible"] is not True
            or stage["fallback"] is not False or stage["inverse"] is not False
            or stage["predicate_known"] is not True or sample["id_rows"] != sample["typed"][0]):
        raise ValueError("unexpected dispatch or body")
    row.update(typed=sample["typed"], ordered=sample["ordered_raw"], trace=stage["demand_sha256"],
               counts=[stage[k] for k in COUNT], common=[stage[k] for k in COMMON])
    return row, [stage["weight_reads"], stage["weight_chunks"]]


def project(panel, args):
    header = json.loads((args.private / "source.json").read_bytes())
    private = args.private / "workers"
    origin = json.loads((private / "origin.json").read_bytes())
    if origin != dict(worker_sha256=digest(args.binary.read_bytes()), revision=panel.revision):
        raise ValueError("worker identity changed")
    header.update(origin, logs={})
    attempts = []
    for arm, policy in panel.policies.items():
        folder = private / f"{policy}-{CAP}"
        raw, ledger = (folder / k for k in ("attempts.jsonl", "budget.jsonl"))
        header["logs"][arm] = [digest(f.read_bytes()) for f in (raw, ledger)]
        budgets = linked.records(ledger, len(header["queries"]), CAP)
        attempts.append([unwrap(policy, s, b) for s, b in zip(linked.lines(raw), budgets, strict=True)])
    yield header
    for group in zip(*attempts, strict=True):
        common, probes = zip(*group, strict=True)
        # Factor out a shared audit record only after exact comparison.
        if any(row != common[0] for row in common) or None in probes:
            yield dict(disagreement=group)
        else:
            yield dict(**common[0], probes=probes)


def report(path, panel=ORIGINAL):
    header, *records = linked.lines(path)
    cases = panel.cases()
    settings = source(*fixture(cases), panel.revision)
    settings["forecast_sha256"] = digest(panel.registration.read_bytes())
    if (set(header) != {*settings, "builder_sha256", "worker_sha256", "logs"}
            or any(header[k] != v for k, v in settings.items())
            or not all(linked.signature(header[k]) for k in ("builder_sha256", "worker_sha256"))
            or set(header["logs"]) != set(panel.policies)
            or not all(len(v) == 2 and all(map(linked.signature, v)) for v in header["logs"].values())):
        raise ValueError("unknown acquisition")
    answers = signatures(cases)
    observations = {m: [] for m in panel.sizes}
    failures = []
    for (key, m, i), record in zip(panel.locations(), records, strict=True):
        if "disagreement" in record:
            failures.append(key)
            continue
        counts, probes = panel.predict(m, i)
        if (set(record) != {"id", "status", "start", "reservation", "typed", "ordered", "trace",
                            "counts", "common", "probes"}
                or record["id"] != key or record["status"] != "ok" or not is_count(record["start"])
                or record["start"] != 1 or record["typed"] != answers[key] or not is_count(record["typed"][0])
                or not linked.signature(record["ordered"]) or not linked.signature(record["trace"])
                or record["counts"] != counts or type(record["counts"][3]) is not bool
                or not all(is_count(x) for j, x in enumerate(record["counts"]) if j != 3)
                or record["probes"] != probes or not all(is_count(x) for v in record["probes"] for x in v)
                or len(record["common"]) != len(COMMON) or not all(map(is_count, record["common"]))
                or not is_count(record["reservation"]) or not record["common"][-1] <= record["reservation"] <= CAP << 20):
            raise ValueError(f"unexpected signed-label outcome on {key}")
        observations[m].append(record["probes"])
    if failures:
        raise ValueError(f"unreconciled worker outcomes: {failures}")
    measured = {str(m): frontier(panel, records) for m, records in observations.items()}
    expected = forecast(panel)
    if measured != expected["groups"] or expected != json.loads(panel.registration.read_bytes()):
        raise ValueError("observations differ from frozen forecast")
    return dict(attempts=len(records)*len(panel.policies), verified=len(records)*len(panel.policies), groups=measured)


def main(panel=ORIGINAL):
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="action", required=True)
    command.add_parser("forecast")
    run = command.add_parser("capture")
    run.add_argument("builder", type=Path)
    pack = command.add_parser("project")
    for mode in (run, pack):
        mode.add_argument("binary", type=Path)
        mode.add_argument("private", type=Path)
    run.add_argument("--revision", required=True, choices=[panel.revision])
    run.add_argument("--stop-before", type=float)
    command.add_parser("report").add_argument("runs", type=Path, nargs="?", default=panel.directory / "locations.jsonl")
    args = parser.parse_args()
    if args.action == "forecast":
        print(json.dumps(forecast(panel), sort_keys=True, indent=2))
    elif args.action == "capture":
        capture(panel, args)
    elif args.action == "project":
        for row in project(panel, args):
            print(json.dumps(row, sort_keys=True, separators=(",", ":")))
    else:
        print(json.dumps(report(args.runs, panel), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
