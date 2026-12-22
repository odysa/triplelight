"""Insertion-only alternatives for the two ordinal maps. No changes to query order."""

from collections import Counter
from dataclasses import dataclass
import json

from . import role_startup as replay
from .role_costs import require
from .role_prices import digest


STARTUP = "fdc3d9829ebe5d3f8abd91ef71ba0649655654b948abdf89329c9ddb9d5aae94"
METHODS = ("binary", "prefix", "append", "budget", "shared")


@dataclass(frozen=True)
class Step:
    plain: int
    extra: int
    shifts: int


def steps(order):
    """Derive both possible insertion prices for every seen key by targeting its final gap."""
    seen = []
    for x in order:
        left, stop = 0, len(seen)
        before = touches_max = 0
        while left < stop:
            middle = (left + stop)//2
            touches_max += int(middle == len(seen)-1)
            before += 1
            if x < seen[middle]:
                stop = middle
            else:
                left = middle+1
        moves = len(seen) - left
        if moves:
            extra = 1-touches_max
        else:
            extra = int(before != 0)-before
        yield Step(before, extra, moves)
        seen.insert(left, x)


def axis(order, width):
    """Price the ordinary two byte maps and the no-missing implicit identity."""
    require(width in (len(order), len(order)+1) and sorted(order) == list(range(len(order))),
            "invalid rank permutation")
    recipe = tuple(steps(order))
    shift = sum(s.shifts for s in recipe)
    baseline = replay.lineup.prices(order)
    require((shift, sum(s.plain for s in recipe)) ==
            (baseline["inversions"], baseline["comparisons"]), "different setup")
    return recipe, baseline["moves"], baseline["moves"] if shift or width != len(order) else 0


def charge(axes, method):
    """Use one reserve comparison per factor or one for the entire request."""
    require(method in METHODS, "unknown setup policy")
    credit = 1
    comparisons = 0
    for rows, _, _ in axes:
        if method != "shared":
            credit = 1
        prefix = True
        for trial in rows:
            test = (method == "append" or method == "prefix" and prefix or
                    method in ("shared", "budget") and credit > 0)
            extra = trial.extra if test else 0
            if trial.shifts:
                prefix = False
            credit -= extra
            comparisons += trial.plain + extra
            require(credit >= 0 or method == "append", "excess regret")
    return comparisons


def payback(setup, saving):
    """First whole replay count breaking even, with None denoting never."""
    if saving < 0 or (saving == 0 and setup):
        return None
    return (setup+saving-1)//saving if saving and setup else 1


def prices(axes, total, finger, linear):
    work = {method: charge(axes, method) for method in METHODS}
    require(work["shared"] <= 1+work["binary"] <= 1+total, "setup allowance")
    work["eager"] = total
    summary = Counter(n=1, moves=sum(r[1] for r in axes), implicit=sum(r[2] for r in axes),
                      finger=finger, linear=linear)
    for method, setup in work.items():
        summary[method] += setup
        summary[method+"_over"] += int(setup > total)
        replay.compare(summary, method, setup + finger, linear)
        need = payback(setup, linear-finger)
        summary[f"{method}_repeat_{need or 'never'}"] += 1
    return summary


def verify():
    require(digest(replay.PACKET.read_bytes()) == STARTUP, "different startup schedule")
    tape = json.loads(replay.PACKET.read_bytes())
    orders = json.loads(replay.lineup.PACKET.read_bytes())
    replay.verify(tape)
    groups = {}
    for family in ("panels", "extras"):
        for name, lines in tape[family].items():
            roster = replay.lineup.decode(orders[family][name])
            axes = {key: axis(order, width) for key, (width, order) in roster.items()}
            for (mode, policy, _), (row, _) in replay.decode(lines).items():
                if max(row["left"], row["right"]) > 128:
                    continue
                kind = "Raw" if mode == "Raw" else "Group"
                # Forward and Paired use the right factor first. Reverse uses only left.
                pair = [axes[kind, i] for i in (1, 0)]
                require(charge(pair, "binary") == row["setup"], "different eager price")
                for when, directions in (("first_", ("first_f", "first_r")), ("", ("forward", "reverse"))):
                    if when and not row["positive"]:
                        continue
                    active = [axis for axis, k in zip(pair, directions, strict=True) if row[k]]
                    summary = prices(active, row["setup"], row[when+"finger"], row[when+"linear"])
                    tags = [family, family+"/"+policy]
                    if row["right"] == 128 and row["left"] <= 16:
                        tags.append("mixed")
                    for label in tags:
                        groups.setdefault(when+label, Counter()).update(summary)
    return groups


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2, sort_keys=True))
