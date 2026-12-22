"""Fixed graph rosters, laws and unit accounting for multi-source schedules."""

from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path

from .worlds import panel, earliest

RESULTS = Path(__file__).resolve().parents[2] / "results/runtime-accounting/chain/layers"
ARMS = ("fifo", "barrier", "closed_fifo", "closed_barrier")
WORLD_WIDTHS = range(3, 33)
LEAVES = (0, 8)


def compact(record):
    return json.dumps(record, separators=(",", ":"), sort_keys=True).encode()


def digest(record):
    return sha256(compact(record)).hexdigest()


def show(record):
    print(json.dumps(record, sort_keys=True, indent=2))


def indexed():
    for q in WORLD_WIDTHS:
        for leaves in LEAVES:
            for name, world in panel(q, leaves):
                yield (q, leaves, name), world
    yield (3, 0, "failed"), earliest(3, failed=True)


def direct():
    for n in (3, 4):
        masks = [(i, j) for i in range(n) for j in range(n) if n == 3 or i != j]
        orders = (
            [s for k in range(1, n + 1) for s in permutations(range(n), k)]
            if n == 3
            else [(0, 1, 2), (0, 1, 2, 3)]
        )
        for code in range(1 << len(masks)):
            graph = [[] for _ in range(n)]
            for bit, (u, v) in enumerate(masks):
                if code & (1 << bit):
                    graph[u].append(v)
            for seeds in orders:
                yield graph, seeds


def registration():
    named = [(ticket, digest(world)) for ticket, world in indexed()]
    tiny = sha256()
    count = 0
    for graph, seeds in direct():
        tiny.update(compact((graph, seeds)) + b"\n")
        count += 1
    return dict(
        format="chain-rounds-v1",
        policies=list(ARMS),
        reference_strategy="fixed_source_order",
        direct=count,
        direct_sha256=tiny.hexdigest(),
        witnesses=len(named),
        witness_sha256=digest(named),
        game_widths=[1, 128],
        measured_widths=[3, 32],
        leaves=list(LEAVES),
        weight="outdegree_plus_one",
        native_witnesses=len(named),
        native_modes=len(ARMS),
        initial_control="failed_earliest_length_i",
    )


if __name__ == "__main__":
    show(registration())
