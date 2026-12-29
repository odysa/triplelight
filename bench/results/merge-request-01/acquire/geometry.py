"""Predict BI11 logical block geometry without reading a store or enumerating the graph."""

from functools import lru_cache
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as p

N, BLOCK, MORSEL = 880000, 256, 8192
OFFSET = 2 * 17600000 + 880000 + 80 + 11000 + 110000 + 2 * 8800000


def rank(product, size=N):
    """Count earlier decimal tokens of each length. Digits precede the terminal '>'."""
    if product == 0:
        return 0
    d = len(str(product))
    total = 1  # Product0>
    for k in range(1, len(str(size-1))+1):
        # A shorter token equal to our prefix sorts later. Every longer
        # token sharing our entire prefix sorts earlier.
        stop = product // (10**(d-k)) if k <= d else (product+1)*10**(k-d)
        total += max(0, min(stop, size, 10**k) - 10**(k-1))
    return total


def spans(name):
    products = list(p.products(name))
    if len(products) < 4096 or 20 * len(products) < N:
        return []
    keys = sorted(OFFSET + rank(product) for product in products)
    p.check(len(set(keys)) == len(keys), "rank collision")
    result = []
    for start in range(0, len(keys), MORSEL):
        part = keys[start:start+MORSEL]
        first, last = part[0]//BLOCK, (part[-1]+1)//BLOCK
        upper = [key for key in part if (key+1) % BLOCK == 0]
        selected = {key//BLOCK for key in part} | {(key+1)//BLOCK for key in upper}
        width = last-first+1
        result.append(dict(first=first, last=last, rows=len(part), hits=len(upper),
                           considered=width, selected=len(selected),
                           accepted=4 <= width <= 4096 and 2*len(selected) <= width))
    return result


@lru_cache(None)
def verify():
    raw = (p.HERE/"placement.json").read_bytes()
    p.check(p.sha(raw) == p.decode((p.HERE/"base.json").read_bytes())["parent"]["geometry"],
            "prior geometry digest changed")
    historical, result = p.decode(raw), {}
    for name in p.CASES:
        parts = spans(name)
        prior = historical[name]["morsels"]
        for new, old in zip(parts, prior, strict=True):
            p.check(new == {k: old[k] for k in new}, "shape prediction drift")
        accepted = [m for m in parts if m["accepted"]]
        considered = sum(m["considered"] for m in accepted)
        selected = sum(m["selected"] for m in accepted)
        hits = sum(m["hits"] for m in accepted)
        result[name] = [len(accepted), len(parts)-len(accepted), considered, selected,
                        considered-selected, hits]
    p.check(result == {"types4": [6, 0, 3443, 1091, 2352, 176],
                       "feature7": [0, 6, 0, 0, 0, 0], "types3": [0]*6}, "gate inconsistency")
    return result


if __name__ == "__main__":
    print(p.wire(verify()).decode(), end="")
