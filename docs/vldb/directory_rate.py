"""Check the covering bound with integers and run the finite translated-list decoder."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from math import comb


def require(ok, why):
    if not ok:
        raise ArithmeticError(why)


@dataclass(frozen=True)
class Block:
    c: int
    m: int
    b: int
    t: int

    def __post_init__(self):
        if not (self.m > 0 and 0 <= self.t <= self.m and self.b >= 1 and self.c > 1 << self.b):
            raise ValueError("invalid dimensions")

    @property
    def fields(self):
        return 1 << self.b

    @property
    def forced(self):
        return max(0, self.m - self.fields * (self.m - self.t))

    @property
    def residual(self):
        return self.c - self.fields + 1

    @property
    def payload_bits(self):
        return self.m * self.b + (self.residual ** (self.m - self.t) - 1).bit_length()

    def volume(self, forced):
        free = self.m - forced
        return self.fields ** forced * sum(
            comb(free, k) * (self.fields - 1) ** k * self.residual ** (free - k)
            for k in range(max(0, self.t - forced), free + 1)
        )

    def exp_rate(self):
        """Return 2^(m R) exactly, including the two branch boundaries."""
        m, t, c, width, l = self.m, self.t, self.c, self.fields, self.residual
        if c * t <= m * (width - 1):
            return Fraction(1)
        if width * t >= m * (width - 1):
            return Fraction(c ** m, width ** m * l ** (m - t))
        return Fraction(c ** m * t ** t * (m - t) ** (m - t),
                        m ** m * (width - 1) ** t * l ** (m - t))

    def encode(self, word, center):
        """Return None for an uncovered word. Pack all other words without offsets."""
        tags, digits, misses = 0, 0, 0
        for j, (x, a) in enumerate(zip(word, center, strict=True)):
            v = (x - a) % self.c
            if j < self.forced:
                if v >= self.fields:
                    return None
            elif v >= self.fields - 1:
                digits += (v - self.fields + 1) * self.residual ** misses
                misses += 1
                v = self.fields - 1
            tags |= v << (self.b * j)
        if self.m - misses < self.t:
            return None
        return tags | (digits << (self.b * self.m))

    def decode(self, center, image, j):
        """Inspect only the requested field before deciding to read more bits."""
        def field(i):
            return (image >> (self.b * i)) & (self.fields - 1)

        v = field(j)
        if j < self.forced or v < self.fields - 1:
            return (v + center[j]) % self.c, True
        n = sum(field(i) == self.fields - 1 for i in range(self.forced, j))
        digits = image >> (self.b * self.m)
        v += (digits // self.residual ** n) % self.residual
        return (v + center[j]) % self.c, False


def audit_rates():
    cases = 0
    for b in range(1, 5):
        w = 1 << b
        for c in (w + 1, w + 2, 3 * w, 10 * w + 1):
            for m in range(1, 17):
                for t in range(m + 1):
                    block = Block(c, m, b, t)
                    rho = block.exp_rate()
                    best = max(block.volume(f) for f in range(m + 1))
                    picked = block.volume(block.forced)
                    require(rho * best <= c ** m, ("converse", block))
                    require((m + 1) * rho * picked >= c ** m, ("cover", block))
                    if w * t >= m * (w - 1):
                        product_bits = rho * w ** m * block.residual ** (m - t)
                        require(product_bits == c ** m, ("joint width", block))
                    cases += 1
    return cases


def cover(block):
    """Construct the tiny public table by greedy shifts of the zero-center region."""
    words = list(product(range(block.c), repeat=block.m))
    region = [x for x in words if all(v < block.fields for v in x[:block.forced])
              and sum(v < block.fields - 1 for v in x[block.forced:]) + block.forced >= block.t]
    require(len(region) == block.volume(block.forced), ("region", block))

    def rank(x, center):
        p = 0
        for v, a in zip(x, center, strict=True):
            p = p * block.c + (v + a) % block.c
        return p

    masks = [sum(1 << rank(x, a) for x in region) for a in words]
    left = (1 << len(words)) - 1
    centers = []
    assignments = {}
    while left:
        k = max(range(len(words)), key=lambda i: (masks[i] & left).bit_count())
        new = left & masks[k]
        require(new != 0, ("uncoverable", block))
        left ^= new
        while new:
            bit = new & -new
            assignments[words[bit.bit_length() - 1]] = len(centers)
            new ^= bit
        centers.append(words[k])
    require(len(assignments) == len(words), ("incomplete", block))
    return centers, assignments


def audit_codec(block):
    centers, assignments = cover(block)
    observed = set()
    minimum = block.m
    for word, i in assignments.items():
        center = centers[i]
        image = block.encode(word, center)
        require(image is not None and image.bit_length() <= block.payload_bits, ("encoder", word))
        require((i, image) not in observed, ("ambiguous", word))
        observed.add((i, image))
        fast = 0
        for j, v in enumerate(word):
            value, hit = block.decode(center, image, j)
            require(value == v, ("answer", word, j))
            fast += hit
        require(fast >= block.t, ("probe budget", word))
        minimum = min(minimum, fast)
    require(len(centers) >= block.exp_rate(), ("too few states", block))
    return len(centers), len(observed), minimum


def table_limits(c):
    """Worst-case bit widths with at most one center per word and no alignment."""
    for budget in (1 << 16, 1 << 20, 64 << 20):
        n = 1
        while True:
            v = c ** n
            width = (v - 1).bit_length() + n * (c - 1).bit_length()
            if v * width > 8 * budget:
                yield n - 1
                break
            n += 1


def audit():
    n = audit_rates()
    graphs = 0
    examples = 0
    for c, m, b in ((3, 5, 1), (4, 4, 1), (5, 4, 2), (8, 3, 2)):
        for t in range(m + 1):
            block = Block(c, m, b, t)
            _, observed, _ = audit_codec(block)
            graphs += observed
            examples += 1
    print(f"directory rate    {n:,} exact inequalities, {examples} covers, {graphs:,} graph encodings")
    for c in (3, 5, 8, 16, 256):
        print("|", c, "|", " | ".join(map(str, table_limits(c))), "|")


if __name__ == "__main__":
    audit()
