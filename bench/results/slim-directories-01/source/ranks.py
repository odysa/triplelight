"""Independent POS range and directory byte check on the ordered key stream of this fixture."""

from itertools import groupby
from trees import require


WIDTH = 256
MAGIC = {
    "stock": "RDFIDX05",
    "literal": "TLSDIR01",
    "repeat": "TLSDIR02",
    "offsets": "TLSDIR03",
}


def recover(first, end, rows, tail, head, frames):
    require(0 <= first <= end - 2 and end <= frames, "run length")
    require(0 <= tail < WIDTH and 0 <= head < WIDTH, "byte counters")
    require(end < frames or not head, "continuation beyond EOF")
    return WIDTH * (first + 1) - 1 - tail, rows if end == frames else WIDTH * end + head


class Fences:
    """Count real rank intervals in one pass. Keep a frame, its boundaries and repeated keys only."""

    def __init__(self):
        self.total = self.begin = self.hits = 0
        self.active = None
        self.ranges = {}
        self.frame = []
        self.keys, self.tail, self.head = [], [], []

    def write(self, line):
        # Subject order within a pair has no effect on fence pairs or their slice lengths.
        _, predicate, obj, dot = line.split()
        require(dot == b".", "malformed fixture triple")
        self.push((predicate, obj))

    def push(self, key):
        if key != self.active:
            require(self.active is None or self.active < key, "fixture pair order")
            self._finish_key()
            self.begin, self.active, self.hits = self.total, key, 0
        self.frame.append(key)
        self.total += 1
        if len(self.frame) == WIDTH:
            self._fence()

    def _finish_key(self):
        if self.hits >= 2:
            self.ranges[self.active] = (self.begin, self.total)

    def _fence(self):
        last = self.frame[-1]
        prev = self.keys[-1] if self.keys else None
        self.keys.append(last)
        self.hits += 1
        self.tail.append(self.frame.count(last) - 1)
        self.head.append(self.frame.count(prev) if last != prev else 0)
        self.frame.clear()

    def finish(self):
        if self.frame:
            self._fence()
        self._finish_key()
        recovered = {}
        first = repeats = endpoints = 0
        frames = len(self.keys)
        for key, equal in groupby(self.keys):
            size = sum(1 for _ in equal)
            end = first + size
            if size >= 2:
                repeats += size - 1
                endpoints += 1 + int(end < frames)
                head = self.head[end] if end < frames else 0
                span = recover(first, end, self.total, self.tail[first], head, frames)
                recovered[key] = span
            first = end
        require(recovered == self.ranges, "recovered range differs from counted rows")
        return Layout(self.total, frames, repeats, len(recovered), endpoints)


class Layout:
    def __init__(self, rows, frames, repeats, runs, endpoints):
        self.rows = rows
        self.frames = frames
        self.repeats = repeats
        self.runs = runs
        self.endpoints = endpoints

    def sizes(self, order):
        literal = 17 * self.frames + 2 * bool(self.rows % WIDTH)
        repeated = literal - (8 * self.repeats if order == "pos" else 0)
        offsets = repeated + (2 * self.runs if order == "pos" else 0)
        return dict(stock=36 * self.frames, literal=literal, repeat=repeated, offsets=offsets)

    def check_fixture(self, fixture):
        fields = ("triples", "frames", "repeat_entries", "runs")
        expected = (self.rows, self.frames, self.repeats, self.runs)
        require(tuple(fixture[k] for k in fields) == expected, "fixture geometry")
        require(self.sizes("pos") == fixture["pos_directory_bytes"], "predicted POS bytes")
        for mode in MAGIC:
            count = self.sizes("pos")[mode] + 3 * self.sizes("spo")[mode]
            require(count == fixture["four_directory_bytes"][mode], "predicted directory total")

    def check_images(self, ledger):
        images = ledger["images"]
        stock = images["stock"]
        require(stock["sha256"] == images["unset"]["sha256"], "unset changed image")
        for mode in MAGIC:
            image = images[mode]
            require(image["distinct_triples"] == self.rows, "triple count")
            saved = 0
            for order in ("spo", "osp", "pso", "pos"):
                sizes = self.sizes(order)
                saved += sizes["stock"] - sizes[mode]
                recorded = image["files"][order]
                physical = mode if mode == "stock" or order == "pos" else "literal"
                require(recorded["magic"] == MAGIC[physical], "layout selection")
                require(recorded["frames"] == self.frames, "frame count")
                require(recorded["directory_B"] == sizes[mode], "recorded directory size")
                require(recorded["payload_B"] == stock["files"][order]["payload_B"], "payload size")
            require(stock["logical_B"] - image["logical_B"] == saved, "total image reduction")
        counts = ledger["comparisons"]["offsets"]["orders"]["pos"]
        require(counts["endpoint_decodes"] == self.endpoints, "directory validation endpoint count")
