"""Schedules for a public matching with hidden split or shared unit charges."""
from fractions import Fraction


def _inverse(mask):
    n = len(mask)
    if not n or set(mask) != set(range(n)):
        raise ValueError("need a nonempty zero-based permutation")
    other = [0]*n
    for i, j in enumerate(mask):
        other[j] = i
    return other


def _opens(mask):
    """Open counts from two ordered prefixes, exposed one row at a time."""
    current = list(range(len(mask)+1))
    yield current
    for partner in mask:
        current = [x+1 if j <= partner else x-1 for j, x in enumerate(current)]
        yield current


def certificates(mask):
    """Peak with all pairs shared, then minimal sets needed to keep this peak."""
    inverse = _inverse(mask)
    n = len(mask)
    high = n+1
    best = [high]*(n+1)
    best[0] = 0
    for opens in _opens(mask):
        for j, active in enumerate(opens):
            before = min(best[j], best[j-1]) if j else best[j]
            best[j] = max(before, active)
    cap = best[n]
    states = [{} for _ in range(n+1)]
    for i, opens in enumerate(_opens(mask)):
        for j, active in enumerate(opens):
            if not (i or j):
                states[0] = {0: ""}
                continue
            if active > cap:
                states[j] = {}
                continue
            candidates = {}
            if i:
                partner = mask[i-1]
                needed = 1 << partner if active == cap and partner >= j else 0
                for req, word in states[j].items():
                    candidates[req | needed] = word+"r"
            if j:
                needed = 1 << (j-1) if active == cap and inverse[j-1] >= i else 0
                for req, word in states[j-1].items():
                    candidates[req | needed] = word+"c"
            keep = {}
            for req in sorted(candidates, key=int.bit_count):
                if not any(other & req == other for other in keep):
                    keep[req] = candidates[req]
            states[j] = keep
    return cap, states[n]


def advice_value(mask, messages=1):
    """Minimax expected ratio with advice chosen before private randomness."""
    if messages < 1 or not isinstance(messages, int):
        raise ValueError("need a positive integer number of messages")
    cap, options = certificates(mask)
    group = (len(options)+messages-1)//messages
    return 1+Fraction(group-1, group*cap)


def heads(mask):
    """Representative word and viable head pairs for shared peak at most two."""
    inverse = _inverse(mask)
    word = []
    forks = []
    crossing = 0
    for i, partner in enumerate(mask):
        if not crossing:
            word.append("rc")
            if partner != i:
                forks.append((i, partner))
        elif partner < i:
            word.append("rc")
        elif inverse[i] < i:
            word.append("cr")
        else:
            return None
        crossing += int(partner > i)-int(inverse[i] < i)
        if crossing > 1:
            return None
    return "".join(word), forks


def worst(n):
    """Exact oblivious minimax ratio for the worst publicly known permutation."""
    if n < 1:
        raise ValueError("need a nonempty side")
    return Fraction(3, 2)-Fraction(1, 2 << (n//2))
