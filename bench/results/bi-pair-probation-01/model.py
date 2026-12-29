"""Finite ordinary-column traces. All work and capacity guards pass unless specified."""

import csv
from itertools import product
from source import require, read

EPOCH = 64
TRACE = "db3b6d789ffb5eed5a1eaae36392788a3c1a8dc576a7dab173af42d845573b54"


def touch(state, now):
    if state is None:
        return "candidate", 1, now
    kind, heat, last = state
    shift = min(4, now // EPOCH - last // EPOCH)
    heat = min(15, 1 + (heat >> shift))
    ready = kind == "ready" or heat >= 2
    return ("ready" if ready else "candidate"), heat, now


def cold(entries):
    misses = [e for e in entries if e is None or e[0] != "ready"]
    return bool(misses) and all(e is not None and e[0] != "terminal" and e[1] < 2 for e in misses)


def request(entries, pending, defer):
    # A single repeated pair, queried only if the ordinary route is unavailable.
    if all(e and e[0] == "ready" for e in entries):
        return "columns", pending
    if pending == "live":
        return "hit", pending
    if pending is None:
        return "register", "seen"
    if pending == "seen" and defer and cold(entries):
        return "defer", "deferred"
    return "build", "live"


def visits(offset, defer, gap=0):
    states, pending = (None, None), None
    for visit in range(4 if gap else 3):
        start = offset + 2 * visit + (gap if visit >= 2 else 0)
        states = tuple(touch(entry, start + i) for i, entry in enumerate(states, 1))
        action, pending = request(states, pending, defer)
        ready = "".join(mark for mark, entry in zip("KV", states) if entry[0] == "ready")
        yield (ready or "-", action)


def phases():
    rows = ["prior_probes\tready_on_second\tindependent_on_second\tdefer_cold_on_second\tboth_on_third"]
    for offset in range(EPOCH):
        # Independent derivation via the exact two visit epochs for each predicate.
        ready = "".join(mark for i, mark in enumerate("KV", 1)
                        if (offset + i) // EPOCH == (offset + i + 2) // EPOCH) or "-"
        require(ready == {60: "K", 61: "-", 62: "V"}.get(offset, "KV"), "phase identity")
        actions = []
        for defer in (False, True):
            expected = "columns" if ready == "KV" else ("defer" if defer else "build")
            trace = list(visits(offset, defer))
            require(trace == [("-", "register"), (ready, expected), ("KV", "columns")],
                    "visit schedule")
            actions.append(trace[1][1])
        rows.append("\t".join([str(offset), ready, *actions, "columns"]))
    require(list(visits(62, True, EPOCH)) ==
            [("-", "register"), ("V", "defer"), ("V", "build"), ("KV", "columns")],
            "one more gap")
    return ("\n".join(rows) + "\n").encode()


def capacity():
    n, limit = 1 << 20, 7 << 20
    one = 4 * n + 3 * 8
    nominal_pair = 2 * n + 3 * 4 + (1 << 12) * 8
    require(one + nominal_pair == 6324260 <= limit < 2 * one, "capacity witness")
    # Four equal-sized intervals over subject rank suffice. Values are 21,20,20,20.
    packed = [0, 0]
    for quarter in range(4):
        packed[quarter // 2] += ((1 << 32) + int(quarter > 0)) * (n // 4)
    require([(w >> 32, w & 0xffffffff) for w in packed] ==
            [(n // 2, n // 4), (n // 2, n // 2)], "packed totals")
    ready = ("ready", 2, 64)
    refused = ("candidate", 2, 63)
    # Aging the first predicate again at the second's tick could cause a false deferral.
    require(refused[1] >> (ready[2] // EPOCH - refused[2] // EPOCH) == 1, "age crossing")
    for other in (None, refused, ("terminal", 1, 64)):
        for ordinary in (ready, ("candidate", 1, 64)):
            for entries in ((ordinary, other), (other, ordinary)):
                require(request(entries, "seen", True)[0] == "build", "improper deferral")
                require(request(entries, "live", True)[0] == "hit", "lost live pair")


def predecessor(gate):
    lines = read(gate / "diagnostics.tsv", TRACE).decode().splitlines()
    adaptive = [r for r in csv.DictReader(lines, delimiter="\t")
                if r["suite_phase_api_arm"].endswith("-A")]
    inventory = {"-".join(parts) for parts in
                 product(("bsbm", "bi11"), ("guard", "replica"), ("http", "ids"), ("A",))}
    require({r["suite_phase_api_arm"] for r in adaptive} == inventory and len(adaptive) == 8,
            "adaptive replicas")
    for row in adaptive:
        scale1 = row["suite_phase_api_arm"].startswith("bsbm-")
        fields = ("second_strategy", "second_key_reason", "pair_seen",
                  "pair_ready", "pair_hit", "pair_gate_columns")
        expected = ("columns", "direct", "1", "0", "0", "11") if scale1 else (
            "pair", "encoding", "1", "1", "10", "0")
        require(tuple(row[k] for k in fields) == expected, "predecessor route")
