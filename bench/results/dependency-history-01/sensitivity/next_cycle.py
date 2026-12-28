"""Prospective order for one cycle of the same 474 keys. No solver calls."""
from collections import Counter
from hashlib import sha256


def cycle(cases, seed):
    """Map review, monitor and alternate to case suffix lists. Return eight orders."""
    assert {k: len(v) for k, v in cases.items()} == {"review": 37, "monitor": 28, "alternate": 14}

    def mix(tag, key):
        return sha256(f"next|{seed}|{tag}|{key}".encode()).digest()

    buckets = [[] for _ in range(4)]
    for k, (d, i) in enumerate(("ti", "uz", "vw")):
        for names in cases.values():
            for n, case in enumerate(sorted(names, key=lambda x: mix(d, x))):
                q = (n + k) % 4
                buckets[q].append(d + "-" + case)
                buckets[(q + 2) % 4].append(i + "-" + case)
    assert list(map(len, buckets)) == [119, 118, 119, 118]
    orders = []
    for b in range(4):
        def rank(x):
            return mix(f"block-{b}", x)
        orders.append([x for q in range(4) for x in sorted(buckets[(q-b) % 4], key=rank)])
    return orders + [r[::-1] for r in reversed(orders)]


def verify(groups, keys):
    """Check the prospective construction on the actual names without running queries."""
    names = {k: groups[k+"/ti/http/1"]["cases"] for k in ("review", "monitor", "alternate")}
    opposite = dict(t="i", u="z", v="w")
    for seed in range(4):
        orders = cycle(names, seed)
        positions = []
        for b, order in enumerate(orders):
            assert len(order) == 474 and set(order) == keys and order == orders[7-b][::-1]
            lens = [119, 118, 119, 118] if b % 2 == 0 else [118, 119, 118, 119]
            labels = [q for q, n in enumerate(lens) for _ in range(n)]
            quarters = dict(zip(order, labels, strict=True))
            for k, q in quarters.items():
                if k[0] in opposite:
                    inverse = opposite[k[0]] + k[1:]
                    assert (quarters[inverse] - q) % 4 == 2
            positions.append(quarters)
        for key in keys:
            assert Counter(p[key] for p in positions) == Counter({q: 2 for q in range(4)})
