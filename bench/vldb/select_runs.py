"""Bounded external merge of canonical SELECT rows, with exact multiplicities."""
from contextlib import closing, ExitStack
import gzip
import heapq
from itertools import groupby
from operator import itemgetter

RUN_BYTES = 2 << 20
FAN_IN = 4
# A 128 KiB input object fits after ASCII escaping, 1024 nulls and framing.
FRAME_BYTES = 1 << 20


class Rejected(Exception):
    """A fixed status, never the contents of a binding."""


class Meter:
    """Charge compressed bytes before writing to a scratch file."""

    def __init__(self, output, charge):
        self.output = output
        self.charge = charge

    def write(self, data):
        self.charge(len(data))
        if self.output.write(data) != len(data):
            raise OSError("short scratch write")
        return len(data)


def combine(entries):
    for row, group in groupby(entries, key=itemgetter(0)):
        yield row, sum(map(itemgetter(1), group))


class Runs:
    def __init__(self, root, limit):
        self.root = root
        self.limit = limit
        self.used = self.peak = self.files = 0

    def _charge(self, n):
        # Include the old input runs until their merged output has closed.
        self.used += n
        if self.used > self.limit:
            raise Rejected("scratch_limit")
        self.peak = max(self.peak, self.used)

    def write(self, lines):
        # Canonical JSON escapes embedded newlines. Each physical line is
        # either a deferred binding or a decimal count and a canonical row.
        path = self.root / str(self.files)
        self.files += 1
        with path.open("xb") as raw:
            sink = Meter(raw, self._charge)
            with gzip.GzipFile("", mode="wb", fileobj=sink, compresslevel=1, mtime=0) as out:
                for line in lines:
                    if len(line) + 1 > FRAME_BYTES:
                        raise Rejected("oversized_record")
                    out.write(line + b"\n")
        return path

    def read(self, path):
        with gzip.open(path, "rb") as src:
            while line := src.readline(FRAME_BYTES + 1):
                if len(line) > FRAME_BYTES or not line.endswith(b"\n"):
                    raise OSError("invalid scratch line")
                yield line[:-1]

    def remove(self, path):
        self.used -= path.stat().st_size
        path.unlink()

    def _save(self, entries):
        return self.write(str(count).encode() + b" " + row for row, count in entries)

    @staticmethod
    def _entries(lines):
        for line in lines:
            count, sep, row = line.partition(b" ")
            if not sep or not count.isdigit() or len(count) > 19:
                raise OSError("invalid scratch count")
            yield row, int(count)

    def _merge(self, paths):
        with ExitStack() as stack:
            inputs = [self._entries(stack.enter_context(closing(self.read(p)))) for p in paths]
            yield from combine(heapq.merge(*inputs))

    def _compact(self, paths):
        with closing(self._merge(paths)) as merged:
            output = self._save(merged)
        for path in paths:
            self.remove(path)
        return output

    def _push(self, levels, output):
        # Even one run per row needs at most 32 four-way levels for a signed
        # 64-bit row count. Never keep a path or file handle per input run.
        for group in levels:
            group.append(output)
            if len(group) < FAN_IN:
                return
            output = self._compact(group)
            group.clear()
        levels.append([output])

    def sorted(self, entries):
        levels = []
        batch = []
        size = 0
        for row, n in combine(entries):
            cost = len(row) + 192  # Allow space for tuple, counter, bytes and sort pointers.
            if batch and size + cost > RUN_BYTES:
                batch.sort()
                output = self._save(combine(batch))
                batch.clear()
                size = 0
                self._push(levels, output)
            batch.append((row, n))
            size += cost
        batch.sort()
        if not levels:
            yield from combine(batch)
            return
        paths = [p for group in levels for p in group]
        paths.append(self._save(combine(batch)))
        batch.clear()
        while len(paths) > FAN_IN:
            paths.sort(key=lambda p: p.stat().st_size, reverse=True)
            paths[-FAN_IN:] = [self._compact(paths[-FAN_IN:])]
        yield from self._merge(paths)
        for path in paths:
            self.remove(path)
