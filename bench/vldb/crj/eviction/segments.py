"""Price an ordered stream in memory-bounded, independently verifiable pieces."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from ..prefixes.flow import Checked
from .capture import CAP, read
from .intervals import bounds


WIDTH = 8192


def partition(rows, certs, capacity, *, width=WIDTH, passes=8, solver=None):
    """Yield interval certificates. A single blocked chunk proves infeasibility."""
    if type(width) is not int or width < 1:
        raise ValueError("expected positive chunk width")
    past = {}
    for i in range(0, len(rows), width):
        chunk = rows[i:i + width]
        cost = bounds(chunk, certs, capacity, passes=passes, solver=solver)
        if cost is None:
            yield dict(start=i, size=len(chunk), blocked=True)
            return

        high = {}
        for s, t in chunk:
            for a, b in certs[s, t].points:
                if a + b <= capacity:
                    high[0, s] = max(high.get((0, s), 0), a)
                    high[1, t] = max(high.get((1, t), 0), b)
        credit = min(capacity, sum(min(past.get(v, 0), size) for v, size in high.items()))
        for v, size in high.items():
            past[v] = max(size, past.get(v, 0))
        yield dict(start=i, size=len(chunk), credit=credit, **asdict(cost))


def combine(pieces):
    lower = upper = cuts = rows = 0
    for piece in pieces:
        if rows != piece["start"] or piece["size"] <= 0:
            raise ValueError("chunk gap or overlap")
        if piece.get("blocked"):
            return None
        rows += piece["size"]
        lower += max(0, piece["lower"] - piece["credit"])
        upper += piece["upper"]
        cuts += piece["cuts"]
    return dict(pairs=rows, lower=lower, upper=upper, cuts=cuts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    parser.add_argument("--flow", type=Path)
    parser.add_argument("--slots", type=int, default=CAP)
    parser.add_argument("--all", action="store_true", help="also price the nine smaller batches")
    args = parser.parse_args()
    solver = Checked(args.flow) if args.flow else None
    if not 1 <= args.slots <= CAP:
        parser.error("capacity outside the bounded profiles")
    paths = [args.private / f"{model}-143.jsonl.gz" for model in ("paired", "meeting")]
    if args.all:
        paths.extend(sorted(set(args.private.glob("*.jsonl.gz")) - set(paths)))
    for path in paths:
        header, rows, certs, truth = read(path)
        model = header["strategy"]
        if header["capacity"] != CAP or model not in ("paired", "meeting"):
            raise ValueError("wrong frozen certificate model")
        if path.name != f"{model}-{header['id'].split('/')[-1]}.jsonl.gz":
            raise ValueError("wrong frozen workload")
        pieces = []
        for item in partition(rows, certs, args.slots, solver=solver):
            pieces.append(item)
            print(json.dumps(dict(strategy=model, chunk=item), sort_keys=True), flush=True)
        summary = combine(pieces)
        record = dict(capture=header, aggregate=summary)
        # The initial full-cap series always used its header limit.
        if args.slots != CAP:
            record["slots"] = args.slots
        print(json.dumps(record, sort_keys=True), flush=True)
        del rows, certs, truth


if __name__ == "__main__":
    main()
