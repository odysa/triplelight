"""State bounds for ordinal replay when immutable rows cannot be read again."""
import json
from math import comb

from .ordinal_dispatch import DIRECTORY, THRESHOLDS, envelope


def segments(rows, pairs, first):
    """Each interval has old labels, k new labels and L positions."""
    if type(rows) is not int or type(pairs) is not int or not 1 <= pairs <= rows:
        raise ValueError("invalid support")
    a = start = 0
    for b, stop in [*first, (pairs, rows)]:
        if (type(b) is not int or type(stop) is not int or not a < b <= pairs
                or not b-a <= stop-start <= rows-start):
            raise ValueError("invalid first occurrence")
        yield a+1, b-a-1, stop-start-1
        a, start = b, stop


def states(rows, pairs, first):
    """Exact count for small instances by a restricted-growth recurrence."""
    total = 1
    for old, new, length in segments(rows, pairs, first):
        counts = [1] + [0]*new
        for _ in range(length):
            for j in range(new, 0, -1):
                counts[j] = counts[j-1]+(old+j)*counts[j]
            counts[0] *= old
        total *= counts[new]
    return total


def known_multiplicities(counts):
    """The ordered multiplicities alone also give an exact conditional count."""
    total = 1
    remaining = sum(counts)
    for count in counts:
        if type(count) is not int or count < 1:
            raise ValueError("labels must occur")
        total *= comb(remaining-1, count-1)
        remaining -= count
    return total


def powers(base, exponent):
    """Integer bounds for log2(base**exponent), without storing the full power."""
    lo = hi = 0
    blocks, tail = divmod(exponent, 1024)
    for repetitions, width in ((blocks, 1024), (1, tail)):
        if repetitions and width:
            value = base**width
            lo += repetitions*(value.bit_length()-1)
            hi += repetitions*(value-1).bit_length()
    return lo, hi


def bits(rows, pairs, first):
    """Bracket the minimum fixed-width state size for a given set of first rows."""
    lo = hi = 0
    for old, new, length in segments(rows, pairs, first):
        repeats = length-new
        # Earliest possible introductions give the lower bound. For
        # arbitrary introductions choose their positions and overestimate
        # the alphabet available for every repeat by its final size.
        low, high = powers(old+new, repeats)
        lo += low
        hi += high
        if new and repeats:
            # C(n,k) (k/n)^k ((n-k)/n)^(n-k) <= 1.
            hi += powers(length, length)[1]-powers(new, new)[0]-powers(repeats, repeats)[0]
    return lo, hi


def report():
    records = json.loads((DIRECTORY / "observer.json").read_bytes())
    result = {}
    for row in records["cases"]:
        n, d, starts = row["rows"], row["pairs"], row["first_rows"]
        fixed = [(b, s) for b, s in zip(THRESHOLDS, starts, strict=True) if b < d]
        lo, hi = bits(n, d, fixed)
        tape = envelope(n, d, starts, row["latest_rows"])["suffix"]
        # The suffix layout itself is an injective encoding in this class.
        result[row["id"]] = dict(lower_bytes=(lo+7)//8, upper_bytes=min(tape, (hi+7)//8),
                                 suffix_bytes=tape, rows=n, pairs=d)
    return result


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
