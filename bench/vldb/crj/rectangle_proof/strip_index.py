"""Monotone witness rosters and a separate frozen-first suffix certificate."""
from .expanding import _List


class Links:
    """One ordered list per possible incoming mask, for zero to two witnesses."""
    def __init__(self, n, width, stats):
        self.links = [_List(n) for _ in range(1 << width)]
        self.stats = stats
        stats["link_words"] += len(self.links) * 2 * (n+1)

    def change(self, rank, old, new):
        if old == new:
            return
        for c, chain in enumerate(self.links):
            self.stats["list_tests"] += 1
            if old is None and not (c & new):
                chain.push(rank)
            elif old is not None and not (c & old) and (new is None or c & new):
                chain.discard(rank)

    def start(self, lower=0):
        self.heads = []
        for chain in self.links:
            rank = chain.next[chain.head]
            self.stats["list_tests"] += 1
            while rank < lower:
                rank = chain.next[rank]
                self.stats["list_tests"] += 1
            self.heads.append(rank)

    def take(self, mask):
        # The incoming mask can only gain bits. Every future usable list
        # is a subset of this one, so no such list can lag behind j.
        j = self.heads[mask]
        self.stats["list_tests"] += len(self.links)
        for c, chain in enumerate(self.links):
            if self.heads[c] == j:
                self.heads[c] = chain.next[j]
        return j


class Packed:
    """One disjointness bit per possible mask, aggregated by interval OR."""
    def __init__(self, n, width, stats):
        self.n, self.size = n, 1 << (n-1).bit_length() if n else 1
        self.words = [0] * (2*self.size)
        self.visible = [sum(1 << c for c in range(1 << width) if not c & seen)
                        for seen in range(1 << width)]
        self.stats = stats
        stats["tree_words"] += len(self.words) + len(self.visible)

    def change(self, rank, old, new):
        if old == new:
            return
        i = self.size + rank
        self.words[i] = self.visible[new] if new is not None else 0
        self.stats["tree_writes"] += 1
        while i > 1:
            i //= 2
            word = self.words[2*i] | self.words[2*i+1]
            self.stats["tree_reads"] += 3
            if self.words[i] == word:
                break
            self.words[i] = word
            self.stats["tree_writes"] += 1

    def start(self, lower=0):
        self.position = lower

    def take(self, mask):
        if self.position == self.n:
            return self.n
        bit = 1 << mask
        i = self.size + self.position
        while True:
            while not i & 1:
                i //= 2
            self.stats["tree_reads"] += 1
            if self.words[i] & bit:
                while i < self.size:
                    i *= 2
                    self.stats["tree_reads"] += 1
                    if not self.words[i] & bit:
                        i += 1
                self.position = i - self.size + 1
                return self.position - 1
            i += 1
            if not i & (i-1):
                return self.n


class Suffix:
    """Check only future partners, including unmatched ranks on a longer axis."""
    def __init__(self, taps, mass):
        n = len(taps)
        self.mass = [0] * (n+1)
        groups = {}
        for i in reversed(range(n)):
            t = taps[i]
            self.mass[i] = self.mass[i+1]
            if t.events and t.events[0][0] is None:
                continue
            self.mass[i] += mass[i]
            label = t.events[0][0] if t.events else None
            groups.setdefault(label, []).append(i)
        self.ranks = []
        for label, group in groups.items():
            start = len(self.ranks)
            end = start + len(group)
            self.ranks.extend((i, taps[i].key, label, start, end) for i in group)

    def covers(self, tape, k, cursor, stats):
        ranks = self.ranks
        while cursor < len(ranks):
            i, x, label, first, end = ranks[cursor]
            if i <= k:
                if cursor == first:
                    return True, len(ranks)
                cursor = end
                stats["stale"] += 1
                continue
            if label is not None:
                stats["suffix_memberships"] += int(label != tape.key)
                if label == tape.key or label in tape.seen:
                    cursor = end
                    stats["groups"] += 1
                    continue
            stats["suffix_memberships"] += 1
            if x not in tape.seen:
                stats["misses"] += 1
                return False, cursor
            stats["direct"] += 1
            cursor += 1
        return True, cursor
