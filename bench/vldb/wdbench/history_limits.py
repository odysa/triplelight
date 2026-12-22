"""Opportunity bounds from anonymous last-use distances and variable compulsory widths."""
from collections import Counter, defaultdict

from audit_pack import require, uint


def decode(events):
    keys, widths, last = [], [], {}
    for t, (gap, width) in enumerate(events):
        require(uint(gap) and gap <= t and uint(width,1), "invalid event")
        key = keys[t-gap] if gap else t
        require(not gap or last[key] == t-gap, "stale predecessor")
        last[key] = t
        keys.append(key)
        widths.append(width)
    return keys, widths


def sightings(keys, horizon):
    counts = Counter()
    result = []
    for t, k in enumerate(keys):
        if t > horizon:
            counts[keys[t-horizon-1]] -= 1
        result.append(counts[k])
        counts[k] += 1
    return result


def potential(keys, allowed):
    """Exact hit maximum in an unpriced one-slot schedule with mandatory copy gates."""
    occurrence = Counter()
    openings = {}
    best = active = 0
    for key, admit in zip(keys, allowed, strict=True):
        count = occurrence[key]+1
        occurrence[key] = count
        prior = best
        if key in openings:
            active += 1
            best = max(best, count+openings[key])
        if admit:
            value = prior-count
            openings[key] = max(openings.get(key,value),value)
    return dict(openings=sum(allowed), eligible_keys=len(openings), potential=active, max_hits=best)


def opportunity(keys, widths, allowed, capacity):
    """Two independent exact objectives on a relaxation permitting perfectly nested extents."""
    require(uint(capacity, 1), "no payload")
    previous = defaultdict(list)
    gross = net = 0
    for k, w, admit in zip(keys, widths, allowed, strict=True):
        incoming = previous[k]
        baseline = gross, net
        # Evaluate each active lease at this new possible final use.
        # A row stores its capture ceiling, best left context, sum
        # of capped benefits, and the greatest beneficial fill.
        for row in incoming:
            seen = min(w, row[0])
            row[3] += seen
            row[4] = max(row[4],seen)
            gross = max(gross, row[1]+row[3])
            net = max(net, row[2]+row[3]-row[4])
        if admit:
            incoming.append([min(w,capacity), *baseline, 0, 0])
    return dict(saved=gross, net=net)


def witness(steps, limit, header):
    """Reconstruct copy credit on an earlier prefix schedule without revising its objective."""
    stock = least = limit
    issued = earned = 0
    for _, _, _, _, saved, charge in steps:
        payload = charge-header
        require(uint(payload, 1) and payload <= stock, "witness exceeds bounded stock")
        issued += payload
        earned += saved
        stock -= payload
        least = min(stock, least)
        stock = min(limit, stock+saved)
    return dict(saved=earned, copied=issued, net=earned-issued, minimum=least, final=stock)
