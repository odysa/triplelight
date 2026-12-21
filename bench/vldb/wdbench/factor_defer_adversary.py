"""Replay a deterministic current-key adversary against a single fixed posting."""

from bisect import bisect_left
from collections import Counter
from itertools import product
import json

from factor_scope import require


def transcript(actions):
    # One permanent unreachable key keeps the optional predicate resolved.
    d = len(actions)
    support = {d}
    calls = []
    for key, work in enumerate(actions):
        for action in work:
            if action == "count":
                reply = 2 if key in support else 0
            else:
                require(action == "seek")
                if key in support or work[0] == "seek":
                    reply = key
                else:
                    reply = key + 1
                support.add(reply)
            calls.append((action, key, reply))
    return sorted(support), calls


def check(actions):
    support, log = transcript(actions)
    d, present = len(actions), len(support) - 1
    for action, key, reply in log:
        found = support[bisect_left(support, key)]
        require(reply == (found if action == "seek" else 2 * int(found == key)))
    ordered = present + len({bisect_left(support, i) for i in range(d)})
    require(ordered <= 2 * present + 1)
    require(len(log) >= d + present)
    gap = 2 * len(log) + 1 - 3 * min(d, ordered)
    require(gap >= 0)
    return gap


def exhaustive():
    # Consecutive duplicate calls to a fixed coordinate add cost
    # without supplying information. Include both orders of distinct calls.
    choices = (("count",), ("count", "seek"), ("seek", "count"))
    totals = Counter()
    for d in range(1, 10):
        for actions in product(choices, repeat=d):
            gap = check(actions)
            totals["transcripts"] += 1
            totals["equal"] += int(gap == 0)
    return totals


if __name__ == "__main__":
    print(json.dumps(exhaustive(), sort_keys=True, indent=2))
