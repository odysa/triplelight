"""One exact live minimum per disjoint class, including arbitrary rank moves."""


class Heap:
    """Distinct integer keys. Every erase is physical, including at interior nodes."""
    __slots__ = ("items", "position", "stats", "kind")

    def __init__(self, stats, kind):
        self.stats = stats
        self.kind = kind
        self.items = []
        self.position = {}

    def __len__(self):
        return len(self.items)

    def first(self):
        self.stats[self.kind+"_queries"] += 1
        if self.items:
            return self._read(0)
        return None

    def _read(self, i):
        self.stats["heap_reads"] += 1
        return self.items[i]

    def _assign(self, i, rank):
        self.stats["heap_writes"] += 1
        self.items[i] = rank
        self.position[rank] = i
        self.stats["position_writes"] += 1

    def _up(self, i, rank):
        while i:
            p = (i-1)//2
            v = self._read(p)
            self.stats["heap_compares"] += 1
            if v < rank:
                break
            self._assign(i, v)
            i = p
        self._assign(i, rank)

    def _down(self, i, rank):
        while 2*i+1 < len(self.items):
            child = 2*i+1
            v = self._read(child)
            if child+1 < len(self.items):
                right = self._read(child+1)
                self.stats["heap_compares"] += 1
                if right < v:
                    child += 1
                    v = right
            self.stats["heap_compares"] += 1
            if rank < v:
                break
            self._assign(i, v)
            i = child
        self._assign(i, rank)

    def insert(self, rank):
        self.stats[self.kind+"_inserts"] += 1
        self.stats["position_reads"] += 1
        if rank in self.position:
            raise ArithmeticError("duplicate rank")
        i = len(self.items)
        self.items.append(None)
        self.stats["heap_writes"] += 1
        self._up(i, rank)

    def erase(self, rank):
        self.stats[self.kind+"_erases"] += 1
        self.stats["position_reads"] += 1
        self.stats["position_writes"] += 1
        i = self.position.pop(rank)
        self.stats[self.kind+"_interior"] += i != 0
        last = self.items.pop()
        self.stats["heap_reads"] += 1
        self.stats["heap_writes"] += 1
        if i == len(self.items):
            return
        if i:
            self.stats["heap_compares"] += 1
            if self._read((i-1)//2) > last:
                self._up(i, last)
                return
        self._down(i, last)


class Heads:
    """The top heap contains precisely the minima of the currently uncovered groups."""
    def __init__(self, stats):
        self.top = Heap(stats, "top")
        self.stats = stats
        self.groups = {}
        self.hidden = set()

    def _publish(self, label, old, new):
        self.stats["visibility_tests"] += 1
        if old != new and label not in self.hidden:
            if old is not None:
                self.top.erase(old)
            if new is not None:
                self.top.insert(new)

    def insert(self, label, rank):
        self.stats["head_accesses"] += 1
        group = self.groups.get(label)
        if group is None:
            group = self.groups[label] = Heap(self.stats, "group")
            self.stats["groups_created"] += 1
        old = group.first()
        group.insert(rank)
        self._publish(label, old, group.first())

    def erase(self, label, rank):
        self.stats["head_accesses"] += 1
        group = self.groups[label]
        old = group.first()
        group.erase(rank)
        self._publish(label, old, group.first())
        if not group:
            del self.groups[label]
            self.stats["groups_deleted"] += 1

    def hide(self, label):
        self.stats["visibility_tests"] += 1
        if label in self.hidden:
            raise ArithmeticError("non-distinct label exposure")
        self.hidden.add(label)
        self.stats["head_accesses"] += 1
        group = self.groups.get(label)
        if group:
            self.top.erase(group.first())
            self.stats["hidden_groups"] += 1
            self.stats["hidden_volume"] += len(group)

    def restore(self):
        for label in self.hidden:
            self.stats["head_accesses"] += 1
            group = self.groups.get(label)
            if group:
                self.top.insert(group.first())
                self.stats["restored_groups"] += 1
        self.hidden.clear()
