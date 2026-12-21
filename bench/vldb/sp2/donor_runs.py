"""Static upper bounds on complete-donor reuse in logical POS order."""
from collections import Counter

from prepare import require
from verify_frames import BLOCK

MAX_DESCRIPTORS = 16
MAX_PAYLOAD = 2 * (27 + 24 * BLOCK)


def lane_keys(lanes):
    """Require constant object and predicate columns and a distinct subject lane."""
    return [key if o == p == 0 and s != 193 else 0 for key, o, s, p in lanes]


def profile(offers, pos, lengths, *, capped, carry=False):
    """Partition strict logical runs before costing any executable implementation.

    Records represent successive exact two-donor descriptors. At a cap
    boundary, carry=True keeps one previously authenticated donor.
    """
    calls = total = chain = longest = runs = 0
    previous = None
    batch = load = 0
    for offer in offers:
        contiguous = (previous is not None and previous.pos + 1 == offer.pos
                      and pos[previous.pos][1] + BLOCK == pos[offer.pos][1]
                      and previous.last == offer.first)
        left, right = lengths[offer.first], lengths[offer.last]
        if not contiguous:
            chain = batch = load = 0
            runs += 1
        if capped and (batch >= MAX_DESCRIPTORS or load + right > MAX_PAYLOAD):
            batch = load = 0
        if batch == 0:
            calls += 1
            if not (carry and contiguous):
                load += left
                total += left
        load += right
        total += right
        batch += 1
        chain += 1
        longest = max(longest, chain)
        require(not capped or load <= MAX_PAYLOAD, "batch exceeds physical limit")
        previous = offer
    return dict(selected=len(offers), calls=calls, payload=total, runs=runs, longest=longest)


def describe(offers, pos, lengths, keys):
    uses = Counter()
    for offer in offers:
        require(offer.last == offer.first + 1, "expected two consecutive donors")
        uses.update([offer.first, offer.last])
    require(max(uses.values()) <= 2, "donor multiplicity")
    eligible = [o for o in offers if keys[o.first] and keys[o.first] == keys[o.last]]
    total = sum(lengths[i] * count for i, count in uses.items())
    unique = sum(lengths[i] for i in uses)

    def attempts(items):
        separate = sum(lengths[o.first] + lengths[o.last] for o in items)
        return dict(separate_payload=separate, unlimited=profile(items, pos, lengths, capped=False),
                    restart=profile(items, pos, lengths, capped=True),
                    carry=profile(items, pos, lengths, capped=True, carry=True))

    return dict(single=sum(k == 1 for k in uses.values()), double=sum(k == 2 for k in uses.values()),
                unique=unique, repeated=total - unique, lower_bound=(total + 1) // 2,
                logical=attempts(offers), constant_key=attempts(eligible))
