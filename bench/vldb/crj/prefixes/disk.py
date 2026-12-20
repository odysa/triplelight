"""Demand-paged, private adjacency lists for replay on one immutable predicate."""

from contextlib import contextmanager
from subprocess import Popen, PIPE

from ..oracle.graph import identifier


class Neighbors:
    def __init__(self, side, vertex, exchange):
        self.request = f"{side} {identifier(vertex)}"
        self.exchange = exchange
        self.values = []
        self.degree = None
        self.load()

    def load(self):
        start = self.values[-1] + 1 if self.values else 0
        degree, *more = self.exchange(f"{self.request} {start}")
        if self.degree is not None and self.degree != degree:
            raise ValueError("degree changed during replay")
        self.degree = degree
        if len(more) != min(128, degree - len(self.values)):
            raise ValueError("short or oversized adjacency page")
        for item in more:
            if identifier(item) < start:
                raise ValueError("nonmonotone adjacency")
            start = item + 1
        self.values.extend(more)

    def __len__(self):
        return self.degree

    def __getitem__(self, index):
        if not 0 <= index < self.degree:
            raise IndexError(index)
        while index >= len(self.values):
            self.load()
        return self.values[index]


class Direction:
    def __init__(self, side, exchange):
        self.side, self.exchange = side, exchange
        self.cache = {}

    def get(self, vertex, default):
        if vertex not in self.cache:
            self.cache[vertex] = Neighbors(self.side, vertex, self.exchange)
        return self.cache[vertex]


class DiskGraph:
    known = True

    def __init__(self, child):
        self.child = child
        self.forward = Direction("f", self.exchange)
        self.reverse = Direction("r", self.exchange)
        self.pages = 0

    def exchange(self, line):
        self.child.stdin.write(line + "\n")
        self.child.stdin.flush()
        result = self.child.stdout.readline()
        if not result.endswith("\n"):
            raise EOFError("truncated reader reply")
        self.pages += 1
        return [int(s) for s in result.split()]

    def free(self, s, t, plus):
        if plus or s != t:
            return None
        (active,) = self.exchange(f"a {identifier(s)}")
        if active not in (0, 1):
            raise ValueError("invalid active domain reply")
        return bool(active)

    def orient(self, inverse):
        return (self.reverse, self.forward) if inverse else (self.forward, self.reverse)


@contextmanager
def open_relation(reader, store, triples, iri):
    if not iri or len(iri.splitlines()) != 1 or "\n" in iri or "\r" in iri:
        raise ValueError("expected one predicate")
    with Popen([reader, store, str(triples)], text=True, encoding="utf-8", stdin=PIPE, stdout=PIPE) as child:
        child.stdin.write(iri + "\n")
        try:
            yield DiskGraph(child)
        finally:
            child.stdin.close()
        if child.wait(timeout=60):
            raise RuntimeError("private reader exited unsuccessfully")
