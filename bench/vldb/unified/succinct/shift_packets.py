"""Controlled near-function defects with identical row and column degrees."""

from collections import Counter
from random import Random

from evidence import require
from lane_packets import RECORD

DOSES = (0, 1, 8, 64, 512, 2048, 2875, 2876, 4096)
RUNS = tuple(f"exchange-{e}" for e in DOSES)


def pairs(keys, dose):
    """Exchange only disjoint owners, never turning a set into a bag."""
    half = len(keys)//2
    edits = {}
    for left in range(half):
        if len(edits) == 2*dose:
            break
        right = left+half
        if keys[left] != keys[right]:
            edits[left] = (0, 4*keys[right]+1)
            edits[right] = (1, 4*keys[left])
    require(len(edits) == 2*dose, ("insufficient disjoint swaps", dose))
    return edits


def generate(name, path):
    dose = DOSES[RUNS.index(name)]
    rng = Random(271828)
    keys = [i if i < 2 else rng.randrange(64) for i in range(100_000)]
    edits = pairs(keys, dose)
    before, after = Counter(), Counter()
    defects = 0
    with path.open("xb") as fp:
        for i, k in enumerate(keys):
            values = list(range(4*k, 4*k+4))
            before.update(values)
            if i in edits:
                lane, x = edits[i]
                values[lane] = x
                require(len(set(values)) == 4, i)
                counts = [sum((value % 4) == j for value in values) for j in range(4)]
                defects += sum(count != 1 for count in counts)
            after.update(values)
            rare = 1_000_001+6*i
            terms = [(100_001, code+1) for code in sorted(values)]
            terms.extend((100_001+j//3, rare+j) for j in range(6))
            fp.write(b"".join(RECORD.pack(i+1, p, o) for p, o in terms))
    require(before == after and defects == 4*dose, (name, defects))
    return dict(exchanges=dose, affected=len(edits), defects=defects,
                predicted=max(0, 92056-8*(4+defects)) if dose else 0)
