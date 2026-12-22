"""Run both count policies on a generated graph, including late zeros after overflow."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import product_capture as capture, product_score as scoring
from .terminal_products import Product
from factor_compressed_trials import attempt
from factor_diagnostic import encoded, write
from factor_meter import Meter
from factor_panel import build, release
from factor_scope import digest, require

P = "urn:p"
Q = "urn:q"


def graph():
    return b"".join(f"<urn:s> <{p}> <urn:x{i}> .\n".encode()
                    for p, size in ((P, 256), (Q, 255)) for i in range(size))


def samples():
    for width in (2, 7, 8, 10, 15, 16, 17):
        body = [f"?s{i} <{P}> ?o{i}" for i in range(width)]
        factors = [256] * width
        yield f"power_{width}", body, factors
        if width in (7, 15):
            yield f"below_{width + 1}", [*body, f"?s <{Q}> ?o"], [*factors, 255]
        if width == 17:
            for name, term in (("resolved", "<urn:s> <urn:p> <urn:s>"), ("absent", "?s <urn:r> ?o")):
                yield f"first_{name}", [term, *body], [0, *factors]
                yield f"last_{name}", [*body, term], [*factors, 0]


def items():
    for name, body, factors in samples():
        query = "SELECT (COUNT(*) AS ?n) WHERE { " + " . ".join(body) + " }"
        yield Product(name, query.encode(), tuple(factors), "generated")


def classify(item, mode, row):
    """Storage errors are compatible with a range limit but do not identify their cause."""
    supported = item.count < 1 << (128 if mode == "wide" else 64)
    answer = scoring.compare(row, item.count)
    if supported:
        return answer
    if answer == "storage_error":
        return "outside_storage_error"
    return "outside_" + answer


def exercise(loader, worker, folder):
    folder.mkdir(mode=0o700)
    tool = release(worker, "wdbench-ids", capture.REVISION)
    queries = list(items())
    lookup = {p.query: p for p in queries}
    require(len(queries) == len(lookup))
    meter, attempts = Meter(), []
    with build(loader, graph()) as (store, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (q, mode) in enumerate(capture.assignment(queries)):
            target = folder / str(i)
            item = lookup[q]
            packet = attempt(worker / "wdbench-ids", store, target, mode, item, meter, pool,
                             source["triples"], capture.settings)
            raw = target / "raw.json"
            write(raw, packet)
            row = scoring.score(target, scoring.read(raw), item, mode)
            attempts.append(dict(case=item.key, mode=mode, bits=item.count.bit_length(),
                                 answer=classify(item, mode, row), route=row["route"],
                                 probes=row.get("probes"), shutdown=row.get("shutdown"),
                                 peak=(row.get("memory") or {}).get("peak_reserved_bytes")))
    require(release(worker, "wdbench-ids", capture.REVISION) == tool)
    return dict(worker=tool, source=source, attempts=attempts,
                answers=Counter(r["answer"] for r in attempts), transcript=digest(encoded(attempts)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("loader", "worker", "folder", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, exercise(args.loader, args.worker, args.folder))
