"""Encode the saved search boundary on the unused bits of the recent-owner mask."""

from .role_costs import require


def low(length):
    return (1 << length) - 1


def candidates(m, state):
    reached, flags = state
    return low(m) & ~(reached | flags)


def end(state):
    return state[0], 0


def direct(state, rank, literal, last):
    reached, flags = state
    bit = 1 << rank
    return bool(reached & bit and (not flags & bit or last >= literal))


def apply(m, state, next_position, issued):
    """Call on a leader probe only. A nonleader updates just the separate literal cut."""
    reached, flags = state
    require(0 <= next_position <= m, "invalid search position")
    lower = low(next_position)
    require(not flags & ~reached & ~lower, "revived an excluded owner")
    flags = (flags & reached) | (lower & ~reached)
    if issued is not None:
        bit = 1 << issued
        require(bit & candidates(m, state) and bit & lower, "new rank must precede the new frontier")
        reached |= bit
    return reached, flags


def states(m):
    return 2*3**m - 2**m


def start(m, rank):
    # Sum of 3**i * 2**(m-i-1) over i strictly below rank, after the empty suffix block.
    return 3**m + 3**rank * 2**(m-rank) - 2**m


def encode(m, state):
    """Dense code for the three observable sets. The literal clock stays separate."""
    reached, flags = state
    require(0 <= reached <= low(m) and 0 <= flags <= low(m), "mask width")
    eligible = candidates(m, state)
    t = (eligible & -eligible).bit_length()-1 if eligible else m
    require(not flags >> t, "a later excluded or recent owner follows an eligible one")
    value = 0
    for i in reversed(range(t)):
        digit = 2 if not reached >> i & 1 else flags >> i & 1
        value = value*3 + digit
    if t < m:
        value += start(m, t) + 3**t*(reached >> (t+1))
    return value


def decode(m, number):
    require(0 <= number < states(m), "code outside exposed views")
    reached = flags = 0
    t = m
    if number >= 3**m:
        t = next(i for i in range(m) if number < start(m, i+1))
        above, number = divmod(number-start(m, t), 3**t)
        reached = above << (t+1)
    for i in range(t):
        number, digit = divmod(number, 3)
        reached |= int(digit != 2) << i
        flags |= int(digit != 0) << i
    return reached, flags


def probe(keys, live, value):
    """Return the rank, next position and exact ordered comparison transcript."""
    if live == 0:
        return None, len(keys), []
    lo = (live & -live).bit_length()-1
    hi = live.bit_length()-1
    path = [lo]
    if value < keys[lo]:
        return None, lo, path
    if value == keys[lo]:
        return lo, lo+1, path
    if hi == lo:
        return None, len(keys), path
    path.append(hi)
    if value >= keys[hi]:
        return hi if value == keys[hi] else None, len(keys), path
    if live.bit_count() == 2:
        return None, hi, path
    left, right = lo+1, hi
    while left < right:
        mid = (left+right)//2
        path.append(mid)
        if keys[mid] == value:
            return mid if live >> mid & 1 else None, mid+1, path
        if keys[mid] < value:
            left = mid+1
        else:
            right = mid
    return None, left, path


def witness(m, state):
    """Two increasing lists for a claimed view, with one final gap probe."""
    reached, flags = state
    keys = [2*i+1 for i in range(m)]
    prior = [x for i, x in enumerate(keys) if (reached & ~flags) >> i & 1]
    recent = [x for i, x in enumerate(keys) if (reached & flags) >> i & 1]
    gap = next((i for i in range(m) if candidates(m, state) >> i & 1), m)
    return keys, (prior, recent + [2*gap])


def replay(keys, lists):
    """Compare the explicit position and two-mask form after each prefix."""
    mask = 0, 0
    seen = 0
    m = len(keys)
    for arrivals in lists:
        mask = end(mask)
        earlier = seen
        finger = 0
        require(arrivals == sorted(set(arrivals)), "not an increasing list")
        for value in arrivals:
            live = low(m) & ~(seen | low(finger))
            pick, finger, path = probe(keys, live, value)
            result = probe(keys, candidates(m, mask), value)
            require(result == (pick, finger, path), "different ordered lookup")
            if pick is not None:
                seen |= 1 << pick
            mask = apply(m, mask, finger, pick)
            require((mask[0], mask[0] & ~mask[1]) == (seen, earlier), "wrong generation")
            require(candidates(m, mask) == low(m) & ~(seen | low(finger)), "wrong suffix")
    return mask
