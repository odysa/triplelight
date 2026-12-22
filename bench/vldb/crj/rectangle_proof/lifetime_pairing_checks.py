"""Direct hidden-ticket and physical partner checks independent of the path DP."""
from collections import Counter
from fractions import Fraction
from itertools import combinations, permutations, product
import json

from .lifetime_matching import _words
from .lifetime_order_checks import _orders
from .lifetime_pairing import advice_value, certificates, heads, worst
from .lifetime_shared import Allocation, Shared


def _tickets(mask, shared):
    for i, j in enumerate(mask):
        if shared >> j & 1:
            yield Allocation(1, 0, ((i, j),), (i,), (j,))
        else:
            yield Allocation(1, 0, ((i, j),), (i,))
            yield Allocation(1, 0, ((i, j),), (), (j,))


def _run(mask, word):
    active = set()
    i = j = high = need = 0
    for move in word:
        if move == "r":
            name = mask[i]
            i += 1
        else:
            name = j
            j += 1
        if name in active:
            active.remove(name)
        else:
            active.add(name)
            if len(active) > high:
                high, need = len(active), 0
            if len(active) == high:
                need |= 1 << name
    if active or i != len(mask) or j != len(mask):
        raise ArithmeticError("unfinished")
    return high, need


def _shape(mask):
    for k, bad in ((3, [2, 1, 0]), (4, [2, 3, 0, 1])):
        for seq in combinations(mask, k):
            if [sorted(seq).index(x) for x in seq] == bad:
                return False
    return True


def _physical(mask, options, cap, stats):
    n = len(mask)
    for plan in _orders(n, n):
        at = {cell: t for t, cell in enumerate(plan)}
        base = [0]*(n*n)
        extra = [0]*(n*n)
        first = {}
        for i, j in enumerate(mask):
            start = at[i, j]
            first[j] = start
            one = at[i, n-1]
            two = at[n-1, j]
            for t in range(start, max(one, two)+1):
                base[t] += 1
            for t in range(start, min(one, two)+1):
                extra[t] |= 1 << j
        deduced = sum(1 << j for j, t in first.items() if base[t] == cap)
        successful = 0
        for shared in options:
            price = max(x+(y & ~shared).bit_count() for x, y in zip(base, extra, strict=True))
            if price == cap:
                successful += 1
                if shared != deduced:
                    raise ArithmeticError(("unforced answer", mask, plan, shared, deduced))
        if successful > 1:
            raise ArithmeticError("ambiguous successful first move")
        stats.update(physical=1, histories=len(options), successful=successful)


def _check(mask, words, stats):
    n = len(mask)
    cap, options = certificates(mask)
    pairs = [_run(mask, word) for word in words]
    direct = min(h for h, _ in pairs)
    candidates = {b for h, b in pairs if h == direct}
    minimal = {b for b in candidates if not any(c != b and c & b == c for c in candidates)}
    if direct != cap or minimal != set(options):
        raise ArithmeticError(("critical sets", mask, cap, options, minimal))
    for b, word in options.items():
        if _run(mask, word) != (cap, b):
            raise ArithmeticError("representative")
    for shared in range(1 << n):
        forecast = cap+int(not any(b & shared == b for b in minimal))
        if Shared(n, n, _tickets(mask, shared)).exact() != forecast:
            raise ArithmeticError(("ticket placement", mask, shared))
    info = heads(mask)
    if (cap <= 2) != (info is not None) or _shape(mask) != (cap <= 2):
        raise ArithmeticError("forbidden subsequence")
    if cap == 2:
        witness, forks = info
        active = sum(1 << x for x, y in enumerate(mask) if x != y)
        all_choices = {active - sum(1 << x for x in group) for group in product(*forks)}
        if all_choices != minimal or _run(mask, witness)[0] != cap:
            raise ArithmeticError(("block orientations", mask, witness, forks, minimal, all_choices))
    if n <= 4:
        _physical(mask, options, cap, stats)
    for messages in range(1, len(options)+1):
        groups = [list(options)[a::messages] for a in range(messages)]
        value = max(1+Fraction(len(g)-1, len(g)*cap) for g in groups)
        if value != advice_value(mask, messages):
            raise ArithmeticError("unbalanced groups")
    stats.update(permutations=1, words=len(words), sharing=1 << n, options=len(options),
                 small=int(cap <= 2))
    return 1+Fraction(len(options)-1, cap*len(options))


def cases():
    rows = []
    for n in range(1, 7):
        stats = Counter()
        words = list(_words(n))
        largest = max(_check(p, words, stats) for p in permutations(range(n)))
        if largest != worst(n):
            raise ArithmeticError(("minimax", n, largest))
        rows.append(dict(n=n, ratio=str(largest), **stats))
    return rows


if __name__ == "__main__":
    print(json.dumps(cases(), indent=2))
