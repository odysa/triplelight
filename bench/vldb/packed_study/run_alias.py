"""Strict one-call replacement when a directory alias has no local POS payload."""
from array import array
from collections import Counter
from hashlib import sha256

from stream_certificate import require
from sweep_keys import active
from sweep_strict import post


OVERHEADS = (0, 8, 22)
FREE, PRIVATE, BRIDGE = 1, 2, 3


def screen(words, votes, scratch, lo, hi, groups, cap, weight):
    used = count = 0
    for i in range(lo, hi):
        scratch[i-lo] = count*(cap+1)+used
        width = words[i] >> 23 & 8191
        if not used or used+width > cap:
            count += 1
            used = 0
        used += width
    require(count == groups, "incorrect prefix calls")
    used = count = 0
    for i in range(hi-1, lo-1, -1):
        word = words[i]
        width = word >> 23 & 8191
        before, last = divmod(scratch[i-lo], cap+1)
        if word >> 45 & 16383:
            calls = post(before, last, count, used, 0, cap)
            require(groups-1 <= calls <= groups, "impossible singleton saving")
            if calls < groups:
                votes[i] += weight
        if not used or used+width > cap:
            count += 1
            used = 0
        used += width
    require(count == groups, "incorrect suffix calls")


def admit(words, keys, cap):
    """All nontrivial incidences must lose a primary call when removing this rank alone."""
    votes = bytearray(len(words))
    longest = max((key.end-key.start for key in keys), default=0)
    scratch = array("Q", [0])*longest
    for key in keys:
        a, b = key.start, key.end
        if key.clipped:
            screen(words, votes, scratch, a, b, key.calls, cap, 1)
            votes[a] += 1
            screen(words, votes, scratch, a+1, b, key.full, cap, 1)
        else:
            screen(words, votes, scratch, a, b, key.calls, cap, 2)
    census = Counter()
    for i, word in enumerate(words):
        credit = votes[i]
        votes[i] = 0
        if not (word >> 45 & 16383):
            continue
        left = word >> 44 & 1
        right = words[i+1] >> 44 & 1 if i+1 < len(words) else 0
        mixed = bool(word >> 36 & 255)
        needed = left+right if mixed else left | right
        require(credit <= 2*needed, "unexpected long-key incidence")
        tag = 1+needed if credit == 2*needed else 0
        votes[i] = tag
        census[("blocked", "free", "private", "bridges")[tag]] += 1
    return votes, dict(counts=census, prefix_bytes=longest*scratch.itemsize)


def select(words, keys, cap, admitted, protect, fee):
    """Pick all free aliases and the optimal path of remaining singletons and bridges."""
    require(fee in OVERHEADS, "unsupported metadata cost")
    chosen = bytearray(len(words))
    guaranteed = 0
    for i, tag in enumerate(admitted):
        if tag != FREE:
            continue
        word = words[i]
        width = word >> 23 & 8191
        if not protect or (word >> 45 & 16383) <= width:
            chosen[i] = 1
            guaranteed += width-fee

    upper = unresolved = qualified = 0
    values, steps = [0], []
    for j, key in enumerate(keys):
        raw = volume = maximum = count = 0
        best = bridge = (0, None)
        for i in range(key.start, key.end):
            word = words[i]
            width = word >> 23 & 8191
            raw += width
            if not admitted[i] or protect and (word >> 45 & 16383) > width:
                continue
            maximum = max(maximum, width)
            count += 1
            volume += width-fee
            if admitted[i] == PRIVATE:
                if width-fee > best[0]:
                    best = width-fee, i
            elif admitted[i] == BRIDGE and i == key.start:
                require(j > 0 and keys[j-1].end == i+1, "missing bridge")
                bridge = width-fee, i
            else:
                require(admitted[i] == BRIDGE and i == key.end-1, "invalid long rank")
        quota = min(count, key.calls-1, (key.calls*cap-raw)//(cap-maximum))
        unresolved += int(quota > 1)
        qualified += int(count > 0)
        upper += min(volume, quota*max(0, maximum-fee))
        single = values[-1]+best[0]
        if bridge[0] and values[-2]+bridge[0] > single:
            values.append(values[-2]+bridge[0])
            steps.append((2, bridge[1]))
        else:
            values.append(single)
            steps.append((1, best[1]))
    cursor = len(keys)
    while cursor:
        step, rank = steps[cursor-1]
        if rank is not None:
            chosen[rank] = 1
        cursor -= step
    require(values[-1] <= upper, "excess matching weight")
    outcome = dict(standalone=guaranteed, matched=values[-1], unresolved=unresolved,
                   active=qualified, saving=guaranteed+values[-1],
                   upper=guaranteed+(upper if unresolved else values[-1]))
    return chosen, outcome


def bill(words, chosen, cap):
    """Price both endpoints directly, packing remaining inline bytes across removed ranks."""
    direct = donor = repeats = repeated = duplicate = 0
    starts = retained = cold = warm = 0
    cheaper = equal = dearer = mixed = 0
    worst = best = 0
    for word, share in zip(words, chosen, strict=True):
        if not word >> 44 & 1:
            cold = warm = 0
        k = word >> 36 & 255
        width = word >> 23 & 8191
        if share:
            cost = word >> 45 & 16383
            require(cost and share == 1, "missing projection")
            mixed += int(bool(k))
            cheaper += int(cost < width)
            equal += int(cost == width)
            dearer += int(cost > width)
            worst += cost-width+k*max(0, cost-width)
            best += cost-width+k*min(0, cost-width)
            donor += cost
            repeated += k*cost
            repeats += k
            if k:
                cold = warm = 0
            continue
        direct += width
        if not cold or cold+width > cap:
            starts += 1
            cold = 0
        if not warm or warm+width > cap:
            retained += 1
            warm = 0
        cold += width
        warm += width
        if k:
            starts += k
            duplicate += k*width
            cold, warm = width, 0
    count = cheaper+equal+dearer
    return dict(stored_primary=direct, mixed=mixed, selected=count, widths=[cheaper, equal, dearer],
                primary_bytes=[direct+duplicate, direct],
                primary_calls=[starts, retained], donor_calls=[count+repeats, count],
                donor_bytes=[donor+repeated, donor], delta_bytes=[best, worst])


def panel(words, cap, base):
    keys = active(words, cap)
    allowed, stats = admit(words, keys, cap)
    results = []
    for protect in (False, True):
        for fee in OVERHEADS:
            mask, summary = select(words, keys, cap, allowed, protect, fee)
            costs = bill(words, mask, cap)
            require([x+y for x, y in zip(costs["primary_calls"], costs["donor_calls"])]
                    == base["calls"], "witness increased calls")
            require(not protect or costs["widths"][2] == 0, "unsafe byte cost")
            require(base["stored"]-costs["stored_primary"]-fee*costs["selected"] == summary["saving"],
                    "wrong storage cost")
            results.append(dict(protect=protect, fee=fee, selection=summary, bill=costs,
                                mask=sha256(mask).hexdigest()))
    return dict(cap=cap, keys=len(keys), results=results, **stats)
