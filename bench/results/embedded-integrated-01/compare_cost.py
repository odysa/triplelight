"""Account for the time change without treating partial output as a result."""

from collections import defaultdict
from verify_order import read, require


def main():
    arms = read()
    buckets = defaultdict(list)
    for a, b in zip(*arms.values(), strict=True):
        routed = a["path"] != b["path"]
        states = tuple(r["state"] == "ok" for r in (a, b))
        label = {
            (True, True): "both ok",
            (True, False): "lost",
            (False, True): "gained",
            (False, False): "both failed",
        }[states]
        buckets[routed, label].append((a, b))
    total = 0
    for (routed, kind), pairs in sorted(buckets.items()):
        old, new = (sum(int(r["ns"]) for r in rs) for rs in zip(*pairs, strict=True))
        total += new - old
        print(
            "routed" if routed else "unchanged",
            kind,
            len(pairs),
            round(old / 1e6, 3),
            round(new / 1e6, 3),
            round((new - old) / 1e6, 3),
        )
        if routed and kind != "both ok":
            for a, b in pairs:
                print(a["key"], a["state"], b["state"], a["rows"], b["rows"])
    require(
        total
        == sum(int(r["ns"]) for r in arms["combined"])
        - sum(int(r["ns"]) for r in arms["off"]),
        "accounting",
    )
    print("total ms delta", round(total / 1e6, 3))


if __name__ == "__main__":
    main()
