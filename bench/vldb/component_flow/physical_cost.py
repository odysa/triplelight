"""Reference counters for supported and unsupported batched input keys."""

from fractions import Fraction

from . import minimax, model

ARMS = (
    "off",
    "reset-count",
    "reset-align",
    "count-1",
    "count-2",
    "count-all",
    "seek-1",
    "seek-2",
    "seek-all",
    "omit",
    "coin-0",
    "coin-1",
    "coin-max",
)
GUARD = (
    "vertices frontier scratch batches omissions work lookups closure leading "
    "spoke counts probes initialization"
).split()
LEDGER = (
    "peak admitted materialized materialized_bytes refusals refused spill unwound reserved live cleanup"
).split()
COLUMNS = ["case", "mode", "arm", "status", "rows", "decision"] + GUARD + LEDGER


def seeded(instance, arm):
    """Direct serial offsets. The seeded stream is a deterministic
    control. No expectation or statistical independence is assumed.
    """
    n, k = len(instance.primary), len(instance.fixed)
    p, _ = minimax.policy(n, k)
    state = {"coin-0": 0, "coin-1": 1, "coin-max": (1 << 64) - 1}.get(arm)
    positions = [0] * n
    previous = None
    leading = n
    fixed = omissions = 0
    while True:
        heads = [row[i] if i < len(row) else None for i, row in zip(positions, instance.primary)]
        c = min((h for h in heads if h is not None), default=None)
        if c is None:
            break
        order = [j for j in range(k) if j != previous]
        if previous is not None:
            order.append(previous)
        winner = None
        end = c
        for j in order:
            if j == previous and winner is not None:
                if state is not None:
                    state = (6364136223846793005 * state + 1442695040888963407) % (1 << 64)
                if state is None or Fraction(state, 1 << 64) < p:
                    omissions += 1
                    break
            fixed += 1
            row = instance.fixed[j]
            target = next((x for x in row if x >= c), None)
            if end is not None and (
                target is None or target > end or target == end and winner is not None and j < winner
            ):
                end, winner = target, j
        if winner is None or end is None:
            break
        moved = []
        for j, row in enumerate(instance.primary):
            if heads[j] is not None and heads[j] < end:
                leading += 1
                moved.append(heads[j])
                while positions[j] < len(row) and row[positions[j]] < end:
                    positions[j] += 1
        previous = winner if min(moved) != max(moved) else None
    return leading, fixed, omissions


def serial(instance, scalar):
    leading = fixed = processed = 0
    for row in instance.primary:
        trace = model.sweep(
            model.Instance((row,), instance.fixed), (1,) * len(instance.fixed), scalar=scalar, reset=True
        )
        leading += sum(trace.primary)
        fixed += sum(trace.fixed)
        if trace.hit is not None:
            break
        processed += 1
    return leading, fixed, processed


def predict(instance, arm):
    n, k = len(instance.primary), len(instance.fixed)
    support = set.intersection(*map(set, instance.fixed))
    rows = 2 * sum(x in support for row in instance.primary for x in row)
    if arm == "off":
        return dict(rows=rows, decision="None", **dict.fromkeys(GUARD, 0))
    processed = 0 if rows else n
    omitted = 0
    count = arm.startswith("count-") or arm == "reset-count"
    grouped = not arm.startswith("reset-")
    if not grouped:
        leading, fixed, processed = serial(instance, count)
    elif arm.startswith(("count-", "seek-")):
        width = {"1": 1, "2": 2, "all": k}[arm.split("-")[1]]
        groups = tuple(min(width, k - i) for i in range(0, k, width))
        trace = model.sweep(instance, groups, scalar=count)
        leading, fixed = sum(trace.primary), sum(trace.fixed)
    else:
        leading, fixed, omitted = seeded(instance, arm)
    # Before the n-owner batch, the anchor itself probes one empty
    # leading posting. The anchor's own closure has a self edge, n
    # distinct predecessors and a terminal miss. Each expanded
    # predecessor has one empty closure posting.
    return dict(
        rows=rows,
        decision="Witness" if rows else "Empty",
        vertices=n + 1,
        frontier=24 * n,
        scratch=16 * n if grouped else 0,
        batches=2 if grouped else 0,
        omissions=omitted,
        lookups=2 * k + 4,
        closure=n + 2 + processed,
        leading=1 + leading,
        spoke=0 if count else fixed,
        counts=int(rows > 0) + (fixed if count else 0),
        initialization=1,
    )
