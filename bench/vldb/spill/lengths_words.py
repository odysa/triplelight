"""Independent cardinality model for packed spill file summaries."""
BITS = (1 << 31)-1
MAXIMUM = 1 << 61
WORD = 1 << 64
CUTS = tuple(1 << (8*k-3) for k in range(1, 8))
HEADER = ("encoding", "count", "case", "lanes", "word", "read_count", "read_lanes", "successor")


def minimum(n):
    return n+sum(max(0, n-threshold) for threshold in CUTS)


def cardinality(n):
    # Sum interval sizes by their constant slope between lane cuts.
    left, result = 0, 0
    for right in (*CUTS, n):
        right = min(right, n)
        first = 8*left-minimum(left)+1
        last = 8*right-minimum(right)+1
        result += (right-left+1)*(first+last)//2
        if right == n:
            return result
        left = right+1
    raise ValueError("missing final interval")


def optimum(plain):
    lo, hi = 0, 1 << 32
    while lo < hi:
        n = (lo+hi+1)//2
        if cardinality(n)+plain <= WORD:
            lo = n
        else:
            hi = n-1
    return lo


DENSE = optimum(MAXIMUM)
SIZES = tuple(sorted({0, 1, 2, MAXIMUM-1, MAXIMUM} |
                     {n+i for n in (*CUTS, BITS, DENSE) for i in (-1, 0, 1)}))


def encode(arm, n, lanes):
    delta = lanes-minimum(n)
    if arm == "bits":
        return n+(delta << 31) if n <= BITS else (7 << 61)+n-1
    if arm == "dense":
        return ((cardinality(n-1) if n else 0)+delta if n <= DENSE
                else cardinality(DENSE)+n-1)
    raise ValueError("unknown layout")


def forecast():
    for arm, limit in (("bits", BITS), ("dense", DENSE)):
        for n in SIZES:
            lo, hi = minimum(n), 8*n
            for case, lanes in (("low", lo), ("middle", (lo+hi)//2), ("high", hi)):
                word = encode(arm, n, lanes)
                successor = encode(arm, n+1, lanes+8) if n < MAXIMUM else "invalid"
                yield arm, n, case, lanes, word, n, (lanes if n <= limit else "plain"), successor


if __name__ == "__main__":
    print(*HEADER, sep="\t")
    for row in forecast():
        print(*row, sep="\t")
