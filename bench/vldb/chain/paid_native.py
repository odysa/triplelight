"""Compare the traversal gate with all earlier schedules, including observation costs."""

import gzip
import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from . import native
from .model import require
from .paid import guarded
from .paid_plan import ARMS, PUBLIC, registration, roster
from .protocol import RESULTS, digest, show

SOURCE = "86ede8132f7a2e7c188ad79a65aa2ed4cfe33869"


def entries():
    return "".join(native.line(world) for _, world in roster()).encode("ascii")


def predict(graph, seeds, state, pure):
    q = len(seeds)
    tests = sum(len(graph[s]) for s in seeds)
    # One unit per initial source and one to restore each sent mask.
    alias = 2 * q
    if state.close:
        # Incorporate queued seed masks, close the matrix, then filter
        # the frontier stably. Every queue entry is inspected once.
        alias += q + q * q + len(state.queue)
        direct = {v for s in seeds for v in graph[s] if v != s}
        changed = sum(1 << i for i, s in enumerate(seeds) if s in direct)
        alias += sum((bits & changed).bit_count() for v, bits in state.queue.items() if v not in seeds)
    row = pure[2 if state.close else 0].copy()
    row["work"] += 1 + tests + alias - row["seed_tests"] - row["alias_work"]
    row.update(
        seed_tests=tests,
        alias_work=alias,
        raw_choices=int(not state.close),
        closed_choices=int(state.close),
        returned=state.returned.bit_count(),
    )
    return row


def groups(ticket):
    yield "all"
    kind = ticket[0]
    yield kind
    if kind in ("fixed", "prior", "random"):
        yield f"{kind}.{ticket[-1]}"


def compare(totals, relative, choices, ticket, rows):
    paid = rows[-1]
    for group in groups(ticket):
        counts = choices[group]
        counts.update(raw=paid["raw_choices"], closed=paid["closed_choices"], returned=paid["returned"])
        for arm, row in zip(ARMS, rows, strict=True):
            agg = totals[group][arm]
            agg.update(attempts=1, **{k: row[k] for k in ("seeks", "work", "seed_tests", "alias_work")})
        for arm, i in (("fifo", 0), ("closed_fifo", 2)):
            for metric in ("work", "seeks"):
                delta = paid[metric] - rows[i][metric]
                sign = "higher" if delta > 0 else "lower" if delta < 0 else "equal"
                relative[group][arm][f"{metric}_{sign}"] += 1


def replay(raw):
    plan = json.loads((PUBLIC / "protocol.json").read_bytes())
    require(plan == registration(), "different protocol")
    records = iter(raw.decode("ascii").splitlines())
    # All 301 earlier cases are first and retain their prior output identities.
    data = gzip.decompress((RESULTS / "native.tsv.gz").read_bytes())
    initial = raw.splitlines(keepends=True)[: 5 * plan["families"]["prior"]]
    require(b"".join(x for i, x in enumerate(initial) if i % 5 != 4) == data, "changed prior arms")
    totals = defaultdict(lambda: defaultdict(Counter))
    relative = defaultdict(lambda: defaultdict(Counter))
    choices = defaultdict(Counter)
    attempts = 0
    for case, (ticket, world) in enumerate(roster()):
        graph, seeds, _ = world
        state, traces = guarded(graph, seeds)
        rows = native.trial(records, case, world, traces)
        paid = predict(graph, seeds, state, rows)
        native.check(records, case, "PaidFifo", paid, traces[2 if state.close else 0])
        compare(totals, relative, choices, ticket, [*rows, paid])
        attempts += len(ARMS)
    require(next(records, None) is None and attempts == 5 * plan["cases"], "unexpected attempts")
    return dict(
        source=SOURCE,
        protocol=digest(plan),
        input_sha256=sha256(entries()).hexdigest(),
        raw_sha256=sha256(raw).hexdigest(),
        complete=attempts,
        attempts=attempts,
        choices=choices,
        totals=totals,
        paid_relative_to=relative,
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("input", "replay", "derive"))
    parser.add_argument("raw", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command == "input":
        print(entries().decode("ascii"), end="")
        return
    target = PUBLIC / "native.tsv.gz"
    if args.command == "derive":
        if args.raw is None:
            parser.error("expected a raw TSV path")
        raw = args.raw.read_bytes()
        result = replay(raw)
        with target.open("xb") as f:
            f.write(gzip.compress(raw, mtime=0))
    else:
        result = replay(gzip.decompress(target.read_bytes()))
    show(result)


if __name__ == "__main__":
    main()
