"""Single-reference contact certificates and exact matching when no key can pay twice."""
from array import array

from frame_transfer import CAP
from stream_certificate import require


def post(prefix, left, suffix, right, width, cap):
    """Optimum primary count with one designated middle frame."""
    a = left if prefix else cap
    b = right if suffix else cap
    if a+b+width <= cap:
        return prefix+suffix-1
    return prefix+suffix+int(min(a, b)+width > cap)


def screen(words, votes, scratch, lo, hi, groups, gain, cap):
    used = count = 0
    for i in range(lo, hi):
        scratch[i-lo] = count*(cap+1)+used
        width = words[i] >> 23 & 8191
        if not used or used+width > cap:
            used = 0
            count += 1
        used += width
    require(count == groups, "different primary total")
    used = count = 0
    for i in range(hi-1, lo-1, -1):
        before, tail = divmod(scratch[i-lo], cap+1)
        word = words[i]
        width = word >> 23 & 8191
        require(post(before, tail, count, used, width, cap) == groups, "incorrect contact")
        if word >> 45 & 16383 and post(before, tail, count, used, 22, cap) == groups-1:
            votes[i] += gain
        if not used or used+width > cap:
            used = 0
            count += 1
        used += width
    require(count == groups, "reverse partition mismatch")


def contacts(words, keys, votes, cap=CAP):
    width = max((k.end-k.start for k in keys), default=0)
    scratch = array("Q", [0])*width
    for rank in range(len(words)):
        votes[rank] = 0
    for key in keys:
        a, b = key.start, key.end
        if key.clipped:
            screen(words, votes, scratch, a, b, key.calls, 1, cap)
            # A first rank is absent from the clipped suffix. No saving is required there.
            votes[a] += 1
            screen(words, votes, scratch, a+1, b, key.full, 1, cap)
        else:
            screen(words, votes, scratch, a, b, key.calls, 2, cap)
    return width*scratch.itemsize


def match(words, keys, votes, mask, protect_bytes):
    """Maximum saving among eligible choices restricted to one incidence per key."""
    prefixes = [0]
    steps = []
    private = links = exposed = unresolved = upper = 0
    for j, key in enumerate(keys):
        best = (0, None)
        bridge = (0, None)
        eligible = volume = largest = 0
        for i in range(key.start, key.end):
            word = words[i]
            m = (word >> 36 & 255)+1
            if votes[i] != 2*m:
                continue
            width = (word >> 23 & 8191)-22
            donor = word >> 45 & 16383
            require(m <= 2 and donor, "incomplete eligibility")
            eligible += 1
            volume += width
            largest = max(largest, width)
            if protect_bytes and donor > width:
                continue
            if m == 1:
                private += 1
                if width > best[0]:
                    best = width, i
            elif i == key.start:
                require(j > 0 and keys[j-1].end == i+1, "nonadjacent eligible boundary")
                links += 1
                bridge = width, i
            else:
                require(i == key.end-1, "nonterminal mixed rank")
        room = min(key.ceiling, eligible)
        exposed += int(eligible > 0)
        unresolved += int(room > 1)
        upper += min(volume, key.ceiling*largest)
        cost = prefixes[-1]+best[0]
        if bridge[0] and prefixes[-2]+bridge[0] > cost:
            prefixes.append(prefixes[-2]+bridge[0])
            steps.append((2, bridge[1]))
        else:
            prefixes.append(cost)
            steps.append((1, best[1]))
    for i in range(len(words)):
        mask[i] = 0
    cursor = len(keys)
    selected = 0
    while cursor:
        back, rank = steps[cursor-1]
        if rank is not None:
            mask[rank] = 1
            selected += 1
        cursor -= back
    require(prefixes[-1] <= upper, "matching exceeds physical ceiling")
    return dict(eligible=private+links, bridges=links, covered=exposed, unresolved=unresolved,
                selected=selected, saving=prefixes[-1], upper=upper if unresolved else prefixes[-1])
