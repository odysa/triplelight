"""Deterministic mini generator from supporttruth1179/fixture.py, SHA-256
51ab35c1cdf564500491dc4e48a7b7073b22defd3a835d2c83f913c4111eddb3.
The edge list below has no dependency on either storage reader or packer."""
MAX = (1 << 64)-1


def source():
    yield 1, "I", [(1, 1)]
    yield 3, "H", [(0, 0), (0, 1), (1, 7), (2, 11), (3, MAX), (3, MAX), (MAX, 0)]
    yield 5, "F", [(0, 0), (0, 1), (7, 7), (11, 0), (MAX, 1)]
    yield 8, "I", [(4, i) for i in range(1057)] + [(6, i) for i in range(535)]
    yield 10, "F", [(v, MAX) for v in range(568)]
    yield 11, "H", [(i//3, (i*17)%421) for i in range(1099)]
    yield 12, "I", [(i-i//64, i%683) for i in range(1139)]
    yield 13, "H", [(i, (i*23)%4) for i in range(514)]
    yield 16, "I", [(0 if i==0 else MAX-610+i, MAX-(i*13)%541) for i in range(610)]
    # Ragged high fan-out on overlapping keys.
    for p in range(65, 131):
        yield p, "I" if p%2 else "F", [(5, p), (p, 5), (MAX, p), (p, p)]
    yield MAX-1, "F", [(MAX-1, MAX), (MAX, MAX-1), (MAX, MAX)]
    yield MAX, "I", [(MAX, MAX), (0, MAX), (MAX, 0)]
