"""Logical directory allocation for the private chain family on the audited 64-bit ABI."""


class _Table:
    def __init__(self, width):
        self.width = width
        self.length = self.records = self.slots = 0

    def append(self, grow):
        if self.length >= 3 * self.slots // 4:
            new = max(8, 2 * self.slots)
            grow(4 * new, 4 * self.slots)
            self.slots = new
        if self.length == self.records:
            new = max(4, 2 * self.records)
            grow(self.width * new, self.width * self.records)
            self.records = new
        self.length += 1

    def clear(self):
        self.length = 0
        if self.slots <= 256:
            return 0
        refund = 4 * self.slots + self.width * self.records
        self.slots = self.records = 0
        return refund


class Space:
    """One pass records all new high-water marks and the event triggering each."""
    def __init__(self, n, policy):
        self.window = policy in ("window", "compact")
        self.factor = 2560 + n * (192 if policy in ("sorted", "compact") else 512)
        self.events = self.edges = 2 * n
        self.used = self.factor
        self.high = [(self.factor, None)]
        self.resumed = self.released = 0
        self.row_roots = _Table(48)
        roots = _Table(48)
        self.row_seen = _Table(16)
        self.column_seen = _Table(16)
        for _ in range(n):
            for table in (self.row_roots, roots, self.row_seen, self.column_seen):
                table.append(self._grow)
        # The previous histogram lives until the linked roster is built.
        self.linked = 516 + 48 * n
        self._grow(self.linked, 24 * n)
        if self.window:
            self._grow(8 * n, 0)
            self.released = self._flush()

    def _grow(self, request, refund):
        temporary = self.used + request
        if temporary > self.high[-1][0]:
            self.high.append((temporary, self.events))
        self.used = temporary - refund

    def _flush(self):
        amount = self.row_roots.clear() + self.row_seen.clear()
        self.used -= amount
        return amount

    def advance(self, state):
        if self.window:
            while self.resumed < state["resumed"]:
                self._flush()
                self.row_roots.append(self._grow)
                self.row_seen.append(self._grow)
                self.resumed += 1
        self.events = state["events"]
        if self.edges != state["edges"]:
            # Every physical arrival in this DAG is new to its cursor.
            self.edges += 1
            table = self.column_seen if self.events % 2 else self.row_seen
            table.append(self._grow)

    def limit(self, cap):
        """Return last accepted peak and, on denial, the first refused growth."""
        peak = 0
        for request, event in self.high:
            if cap is not None and request > cap:
                return peak, event, request
            peak = request
        return peak, None, None
