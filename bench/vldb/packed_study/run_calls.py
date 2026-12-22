"""Necessary one-call conditions for contiguous complete V5 descriptors on a single POS key."""
from array import array
from collections import Counter
from dataclasses import dataclass

from stream_certificate import require
from sweep_keys import active
from sweep_strict import contacts, post


LIMIT = 12342
RANKS = 16
LOW, HIGH = 283, 2075
STEP = 32


def possible(word):
    """Full homogeneous triples have two constant fields and one distinct ordered ID lane."""
    width = word >> 23 & 8191
    pair = word >> 45 & 16383
    return (not (word >> 36 & 255) and LOW <= width <= HIGH and not (width-LOW) % STEP
            and 2*LOW <= pair <= 2*HIGH and not (pair-2*LOW) % STEP)


@dataclass
class Lattice:
    """Prepend donor equations, retaining exactly the possible left endpoint lengths."""
    lo: int = LOW
    hi: int = HIGH
    length: int = 0
    paired: int = 0

    def prepend(self, amount):
        if (amount-2*LOW) % STEP:
            return False
        self.lo, self.hi = max(LOW, amount-self.hi), min(HIGH, amount-self.lo)
        if self.lo > self.hi:
            return False
        self.length += 1
        if self.length % 2:
            self.paired += amount
        return True

    @property
    def fresh(self):
        return self.paired if self.length % 2 else self.paired+self.lo

    @property
    def carried(self):
        return self.paired-self.hi if self.length % 2 else self.paired


class Matching:
    """Maximum interval savings on each key, plus singleton bridges to the preceding key."""
    def __init__(self):
        self.prev = self.total = self.nonempty = self.edges = 0

    def add(self, private, bridge):
        self.nonempty += int(bool(private))
        self.edges += int(bool(bridge))
        self.prev, self.total = self.total, max(self.total+private, self.prev+bridge)

    def report(self, loose, multiple):
        require(self.total <= loose, "matching exceeds relaxed local bound")
        return dict(keys=self.nonempty, bridges=self.edges, restricted=self.total,
                    upper=loose if multiple else self.total)


def prefix(words, lo, hi, cap, scratch, shift):
    count = used = total = 0
    for i in range(lo, hi):
        scratch[i-shift] = count*(cap+1)+used
        width = words[i] >> 23 & 8191
        if not used or used+width > cap:
            count += 1
            used = 0
        used += width
        total += width
    return count, total


def scan(words, full, key, cap, votes, separate, held, stats, k, limit):
    """Evaluate every possible batch via backward donor and primary recurrences."""
    lo, hi = key.start, key.end
    count, raw = prefix(words, lo, hi, cap, separate, lo)
    clipped, _ = prefix(words, lo+key.clipped, hi, cap, held, lo)
    require(count == key.calls and clipped == key.full, "unexpected primary counts")
    after = used = volume = largest = 0
    minimum = greedy = 0
    direct = [0, 0]
    bridge = [0, 0]
    groups = [0, 0]
    for j in range(hi-1, lo-1, -1):
        word = words[j]
        width = word >> 23 & 8191
        d = word >> 45 & 16383
        shortest = 22 if d else width
        if not greedy or greedy+shortest > cap:
            minimum += 1
            greedy = 0
        greedy += shortest
        if d:
            gain = width-22
            largest = max(largest, gain)
            volume += gain
            m = (word >> 36 & 255)+1
            if votes[j] == 2*m:
                require(m == 1 or m == 2 and j in (lo, hi-1), "invalid singleton coverage")
                if m == 1 or j == lo:
                    bucket = direct if m == 1 else bridge
                    bucket[0] = max(bucket[0], gain)
                    if d <= gain:
                        bucket[1] = max(bucket[1], gain)
        if j < full and possible(word):
            stats["eligible_width"] += 1
            span = Lattice()
            saved = 0
            for i in range(j, max(lo-1, j-k), -1):
                item = words[i]
                if not possible(item):
                    break
                if not span.prepend(item >> 45 & 16383):
                    stats["inconsistent"] += 1
                    break
                saved += (item >> 23 & 8191)-22
                if span.length < 2:
                    continue
                if span.carried > limit:
                    stats["too_large_with_carry"] += 1
                    continue
                largest = max(largest, saved)
                stats["may_carry"] += 1
                if span.fresh > limit:
                    continue
                stats["fresh"] += 1
                stats["width_win"] += int(span.fresh <= saved)
                n = span.length*22
                cold = post(*divmod(separate[i-lo], cap+1), after, used, n, cap)
                warm = post(*divmod(held[i-lo], cap+1), after, used, n, cap)
                require(cold >= count-1 and warm >= clipped-1, "excessive primary saving")
                stats["cold"] += int(cold < count)
                stats["held"] += int(warm < clipped)
                if cold < count and warm < clipped:
                    stats["joint"] += 1
                    groups[0] = max(groups[0], saved)
                    if span.fresh <= saved:
                        stats["joint_width"] += 1
                        groups[1] = max(groups[1], saved)
        if not used or used+width > cap:
            used = 0
            after += 1
        used += width
    require(after == count and largest < cap, "invalid capacity bound")
    quota = min(count-minimum, (count*cap-raw)//(cap-largest)) if largest else 0
    stats["multiple"] += int(quota > 1)
    stats["positive"] += int(quota >= 1)
    stats["allowance"] += quota
    stats["coarse"] += min(volume, quota*largest)
    return direct, bridge, groups


def audit(words, rows, cap, k=RANKS, limit=LIMIT):
    require(len(words) == (rows+255)//256 and k >= 1 and limit > 0, "invalid sweep size")
    maximum = max((w >> 23 & 8191 for w in words), default=27)
    require(k*(maximum-22) <= cap-2*(maximum-1), "group expansion condition")
    keys = active(words, cap)
    votes = bytearray(len(words))
    memory = contacts(words, keys, votes, cap)
    separate, held = (array("Q", [0])*(memory//8) for _ in range(2))
    require(len(held)*8 == memory, "unsupported packed counter size")
    stats = Counter()
    matches = [Matching(), Matching()]
    plain = [Matching(), Matching()]
    for key in keys:
        singles, bridges, mixed = scan(words, rows//256, key, cap, votes, separate, held,
                                       stats, k, limit)
        for x in range(2):
            matches[x].add(max(singles[x], mixed[x]), bridges[x])
            plain[x].add(singles[x], bridges[x])
    actual = {s: t.report(stats["coarse"], stats["multiple"])
              for s, t in zip(("calls", "both"), matches, strict=True)}
    for name, rule in zip(("single_calls", "single_both"), plain, strict=True):
        actual[name] = rule.total
    return dict(active=len(keys), maximum=maximum, prefix_bytes=2*memory,
                separate_extra=sum(key.calls-1 for key in keys),
                held_extra=sum(key.full-1 for key in keys), stats=stats, **actual)
