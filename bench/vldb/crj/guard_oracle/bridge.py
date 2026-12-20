"""Capture or replay the Rust guard's physical probes on independently generated synthetic inputs."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .__main__ import inputs
from .comparator import check, key, replay, require, response
from .guards import schedule
from .offline import distance

ROOT = Path(__file__).resolve().parents[4]
LIMIT = 32
ORDERS = {1: (0, 1, 2), 2: (1, 2, 0), 3: (1, 0, 2)}
TEST = "bgp::product::shared::capture::capture"


def digest(data):
    return sha256(data).hexdigest()


def groups(truth):
    views = defaultdict(list)
    for i, (_, name, _, _) in enumerate(truth.frames):
        views[name].append(i)
    return views.values()


def fixture(truths):
    """One active graph per call. Positive numbers are IDs, negative numbers encode slots."""
    lines = []
    for t in truths:
        slots = sorted({v for atom in t.case.atoms for v in atom if isinstance(v, str)} |
                       {v for _, _, seed, _ in t.frames for v in seed})
        for indices in groups(t):
            graph = sorted(t.frames[indices[0]][3])
            require(all(sorted(t.frames[i][3]) == graph for i in indices), "inconsistent active graph")
            data = [len(lines), len(slots), len(t.case.atoms), len(graph), len(indices)]
            data.extend(-slots.index(v) - 1 if isinstance(v, str) else v for atom in t.case.atoms for v in atom)
            data.extend(v for triple in graph for v in triple)
            data.extend(t.frames[i][2].get(v, 0) for i in indices for v in slots)
            lines.append(" ".join(map(str, data)))
    return ("\n".join(lines) + "\n").encode()


def capture(payload, *, policy="exact"):
    require(policy in ("exact", "minimal"), "unknown reuse policy")
    with TemporaryDirectory() as work:
        root = Path(work)
        (root / "inputs.txt").write_bytes(payload)
        env = os.environ | {"TL_GUARD_CASE_DIR": work, "CARGO_BUILD_JOBS": "1", "TL_GUARD_REUSE": policy}
        subprocess.run(["cargo", "test", "--locked", "--offline", "-p", "triplelight-exec", "--lib",
                        TEST, "--", "--ignored", "--exact"], env=env, cwd=ROOT, check=True, stdout=sys.stderr)
        return (root / "seeks.txt").read_bytes()


def decode(payload):
    require(payload.endswith(b"\n"), "partial transcript")
    for index, line in enumerate(payload.decode("ascii").splitlines()):
        parts = list(map(int, line.split()))
        require(len(parts) >= 3 and " ".join(map(str, parts)) == line and min(parts) >= 0,
                "noncanonical operation record")
        number, decision, count, *calls = parts
        require(number == index and decision in (0, 1) and 5 * count == len(calls) and count <= LIMIT,
                "operation coverage")
        yield bool(decision), [calls[i:i+5] for i in range(0, len(calls), 5)]


def step(atom, seed, graph, request, observed):
    """Match the integer prefix and seek result before translating to the logical proof model."""
    s, p, o = (seed.get(v) if isinstance(v, str) else v for v in atom)
    probe = request[0] == "seek"
    target = request[3] if probe else 0
    if s is not None:
        expected = [1, s, p, o if o is not None else target]
    elif o is not None:
        expected = [2, p, o, target]
    else:
        expected = [2 if probe and request[2] == 2 else 3, p, 0, target]
    require(observed[:4] == expected, "wrong physical prefix or target")
    order = ORDERS[expected[0]]
    prefix = tuple(x for x in expected[1:3] if x)
    keys = (tuple(edge[k] for k in order) for edge in graph)
    values = (key[len(prefix)] for key in keys if key[:len(prefix)] == prefix)
    value = min((v for v in values if v >= expected[3]), default=0)
    require(observed[-1] == value, "wrong physical successor")
    if probe:
        return value or None
    # A zero/nonzero test needs one successor, even when an exact count would scan a union.
    # Reconstruct the exact count independently for the existing logical operation checker.
    count = sum(1 for _ in response(graph, atom, seed))
    require(bool(count) == (bool(value) and (s is None or o is None or value == o)), "wrong existence test")
    return count


def audit_group(t, indices, transcript, proofs):
    """Consume the transcript against the independent row oracle and the explicit reuse rule."""
    empty, calls = transcript
    cursor = 0
    costs, proven = {}, {}
    complete = True
    no_rows = all(not t.rows[i] for i in indices)
    for i in indices:
        frame = t.frames[i]
        _, _, seed, graph = frame
        identity = key(t.case, frame)
        costs.setdefault(identity, distance(t.case.atoms, frame))
        if not complete:
            continue
        if identity in proven:
            proofs[i] = dict(reuse=proven[identity])
            continue
        logical = proofs[i]["steps"]
        stream = schedule(t.case, seed, "shared")
        request = next(stream, None)
        while request is not None and cursor < LIMIT:
            require(cursor < len(calls), "omitted seek")
            value = step(t.case.atoms[request[1]], seed, graph, request, calls[cursor])
            logical.append([*request, value])
            cursor += 1
            try:
                request = stream.send(value)
            except StopIteration:
                request = None
        complete = replay(t.case.atoms, seed, graph, logical)
        if complete:
            proven[identity] = i
    require(cursor == len(calls) and complete == empty, "unexpected operation or guard decision")
    optimum = sum(costs.values())
    require(not empty or (no_rows and optimum <= cursor), "false empty or unexplained proof")
    return Counter(groups=1, empty_groups=int(no_rows), certified_groups=int(empty),
                   frames_skipped=len(indices) if empty else 0, possible_groups=int(optimum <= LIMIT),
                   impossible_groups=int(no_rows and not isfinite(optimum)),
                   calls=cursor, proofs_cost=cursor if empty else 0,
                   proofs_opt=int(optimum) if empty else 0, limit_reached=int(cursor == LIMIT))


def verify(truths, signature, raw):
    records = iter(decode(raw))
    total, facets = Counter(), defaultdict(Counter)
    calls = []
    misses = []
    worst = Fraction(0)
    for t in truths:
        proofs = [dict(steps=[]) for _ in t.frames]
        selected = [False] * len(t.frames)
        local = Counter()
        for indices in groups(t):
            record = next(records, None)
            require(record is not None, "missing active graph")
            stats = audit_group(t, indices, record, proofs)
            if stats["certified_groups"]:
                worst = max(worst, Fraction(stats["proofs_cost"], stats["proofs_opt"]))
            if stats["empty_groups"] and not record[0]:
                misses.append(dict(query=t.case.key, graph=t.frames[indices[0]][1], frames=len(indices),
                                   calls=stats["calls"], feasible=bool(stats["possible_groups"])))
            calls.append(stats["calls"])
            local.update(stats)
            for i in indices:
                selected[i] = record[0]
        checked = check(t, proofs, LIMIT * local["groups"])
        require(checked["calls"] == local["calls"] and t.combine(selected) == t.expected, "bag mismatch")
        local.update(requests=1, frames=len(t.frames), empty_frames=checked["empty"],
                     discarded_proofs=checked["proved"] - local["frames_skipped"],
                     reuse=checked["reuse"], all_empty=int(not any(t.rows)), all_skipped=int(all(selected)))
        for facet in (t.case.scope, "unit" if len(t.case.seeds) == 1 else "multiple",
                      "optional" if t.case.optional else "mandatory"):
            facets[facet].update(local)
        total.update(local)
    require(next(records, None) is None, "extra active graph")
    calls.sort()
    return dict(format="guard-probes-v1", schedule_sha256=signature,
                fixture_sha256=digest(fixture(truths)), transcript_sha256=digest(raw),
                limit_per_group=LIMIT, maximum=max(calls), worst_ratio=[worst.numerator, worst.denominator],
                misses=misses,
                quantiles={f"p{p}": calls[(len(calls)*p-1)//100] for p in (50, 95, 99)}, total=total, facets=facets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--capture", action="store_true")
    action.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    truths, signature = inputs()
    probes = args.folder / "seeks.txt.gz"
    report = args.folder / "summary.json"
    raw = capture(fixture(truths)) if args.capture or args.rebuild else gzip.decompress(probes.read_bytes())
    result = verify(truths, signature, raw)
    text = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.capture:
        args.folder.mkdir(exist_ok=True)
        require(not report.exists() and not probes.exists(), "refusing to replace a recording")
        with probes.open("xb") as out, gzip.GzipFile(fileobj=out, filename="", mode="wb", mtime=0) as stream:
            stream.write(raw)
        report.write_text(text)
    else:
        require(text == report.read_text() and raw == gzip.decompress(probes.read_bytes()), "trace drift")
    print(json.dumps(result["total"], sort_keys=True))


if __name__ == "__main__":
    main()
