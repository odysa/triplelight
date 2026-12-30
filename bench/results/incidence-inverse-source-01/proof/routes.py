"""Tiny offline construction for arbitrary-size predecessor permutations."""

from itertools import permutations
from random import Random


def require(ok, why):
    if not ok:
        raise ValueError(why)


def width(m):
    if m < 2:
        return 0
    h = (m - 1).bit_length()
    return m*h - (1 << h) + 1


def prepare(dest):
    """Return switch bits in node, top subtree, bottom subtree order."""
    n = len(dest)
    require(sorted(dest) == list(range(n)), "not a permutation")
    if n < 2:
        return []
    by_output = [0] * n
    for i, j in enumerate(dest):
        by_output[j] = i
    color = [-1] * n
    fixed = n - 1 if n & 1 else n - 2
    for start in [fixed, *range(n)]:
        if color[start] != -1:
            continue
        color[start] = 0
        todo = [start]
        while todo:
            i = todo.pop()
            for other in (i ^ 1, by_output[dest[i] ^ 1] if (dest[i] ^ 1) < n else n):
                if other >= n:
                    continue
                if color[other] == -1:
                    color[other] = 1 - color[i]
                    todo.append(other)
                require(color[other] != color[i], "non-alternating")
    if n & 1:
        require(color[by_output[-1]] == 0, "odd bypass")
    else:
        require(color[-1] == 1 and color[-2] == 0, "even bypass")
    controls = [color[2*i] for i in range((n-1)//2)]
    controls += [color[by_output[2*i]] for i in range(n//2)]
    for side in (0, 1):
        controls += prepare([j // 2 for i, j in enumerate(dest) if color[i] == side])
    require(len(controls) == width(n), "route size")
    return controls


def pack(bits):
    raw = bytearray(8 * ((len(bits) + 63) // 64))
    for i, b in enumerate(bits):
        raw[i//8] |= b << (i % 8)
    return bytes(raw)


def get(data, n, index):
    def bit(pos):
        return (data[pos//8] >> (pos % 8)) & 1
    require(0 <= index < n, "invalid input")
    at = 0
    stack = []
    while n > 1:
        pairs, inputs = n//2, (n-1)//2
        half = n - pairs
        child = index//2
        side = index % 2
        if child < inputs:
            side ^= bit(at + child)
        stack.append((at + inputs, pairs, side))
        at += n - 1 + side * width(half)
        index = child
        n = pairs if side else half
    require(index == 0, "leaf port")
    for base, size, side in reversed(stack):
        parity = side ^ (bit(base + index) if index < size else 0)
        index = 2*index + parity
    return index


def tests():
    def verify(p):
        data = pack(prepare(p))
        require(all(get(data, len(p), i) == j for i, j in enumerate(p)), "wrong destination")
    for m in range(2, 20166):
        require(width(m) == m - 1 + width(m//2) + width((m+1)//2), "recurrence")
    total = 0
    for n in range(1, 7):
        for p in permutations(range(n)):
            verify(p)
            total += 1
    rng = Random(1098)
    lengths = [7, 9, 13, 14, 15, 16, 19, 31, 32, 33, 65, 257, 512, 1023]
    for n in lengths:
        p = list(range(n))
        rng.shuffle(p)
        verify(p)
    return dict(all_through_six=total, additional_lengths=lengths, upper_m=20165)
