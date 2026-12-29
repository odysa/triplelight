"""Exact independent tests of the stronger free-marginal slot bounds."""
from fractions import Fraction as Q
from math import ceil, log2


def assignments(d, b, copies):
    # Enforce the low-order digits of the weight congruence one at a time.
    slots = d*copies
    stack = [(slots, copies*sum(b**i for i in range(d)), ())]
    while stack:
        left, rhs, counts = stack.pop()
        if len(counts) == d:
            yield counts
        else:
            for c in range(rhs % b, left+1, b):
                stack.append((left-c, (rhs-c)//b, counts+(c,)))


tests = 0
for d in (3, 5, 7):
    for b in (2*d, 3*d, 4*d):
        for copies in range(1, b):
            assert list(assignments(d, b, copies)) == [(copies,)*d]
            tests += 1
        assert any(z != (b,)*d for z in assignments(d, b, b))
        levels = [2*d*b**i for i in range(d)]
        target = sum(levels)//d
        prob = Q(target-levels[0], levels[-1]-levels[0])
        assert 0 < prob < 1 and prob.denominator % d == 0
        assert d*b <= prob.denominator <= d*sum(b**i for i in range(d-1))
        assert prob*levels[-1]+(1-prob)*levels[0] == target
        # Knuth-Yao exact bit sum for a uniform label by residue recurrence.
        rem, num, period = 1, 0, 0
        while True:
            num = 2*num+rem
            period += 1
            rem = 2*rem % d
            if rem == 1:
                break
        mean = Q(2*num, 2**period-1)
        assert mean > 2 and mean >= ceil(log2(d))
        print(f"D={d} B={b} L_D={mean} lower={d*b} two-level slots={prob.denominator}")
print(f"Unique uniform counts in {tests} congruence systems")
