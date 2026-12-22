"""Finite deterministic game over every legal next physical visit."""
from functools import cache
from fractions import Fraction


def price(product, relative=False):
    """Opponent fixes each ticket on first use. Future tickets can remain shared."""
    n = product.n
    seed, keep, ticket = product.seed, product.keep, product.ticket
    optimum = cache(product.optimum)

    @cache
    def choices(row_lengths):
        opened = sum(v > 0 for v in row_lengths)+row_lengths[0]
        rows, cols = row_lengths.count(n), row_lengths[-1]
        live = product.fixed+opened*seed-(rows+cols)*(seed-keep)
        pending = 0
        result = []
        for i, (j, target) in enumerate(zip(row_lengths, product.mask, strict=True)):
            if j > target and (i >= rows or target >= cols):
                live += ticket
                if i >= rows and target >= cols:
                    pending |= 1 << target
            if j == n or i and row_lengths[i-1] == j:
                continue
            child = row_lengths[:i]+(j+1,)+row_lengths[i+1:]
            charge = seed*(int(i == 0)+int(j == 0))
            bit = 1 << j if j == target else 0
            result.append((child, charge, bit))
        return live, pending, result

    @cache
    def value(row_lengths, split):
        if row_lengths[-1] == n:
            return 0
        live, pending, actions = choices(row_lengths)
        live += (pending & split).bit_count()*ticket
        best = None
        for child, opening, bit in actions:
            worst = 0
            for answer in ((0, bit) if bit else (0,)):
                bill = live+opening+(int(bool(bit))+int(bool(answer)))*ticket
                benchmark = optimum(split | answer)
                now = Fraction(bill, benchmark) if relative else bill-benchmark
                worst = max(worst, now, value(child, split | answer))
                if best is not None and worst >= best:
                    break
            if best is None or worst < best:
                best = worst
        return best

    answer = value((0,)*n, 0)
    states = value.cache_info().currsize
    value.cache_clear()
    choices.cache_clear()
    optimum.cache_clear()
    return answer, states
