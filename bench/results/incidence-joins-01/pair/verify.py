"""Exact verification of a factorized two-edge answer against a sorted SPO stream."""
import argparse
from array import array
from contextlib import ExitStack
import hashlib
import heapq
from itertools import groupby
import json
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory


TRIPLE = struct.Struct("<QQQ")
HEADER = struct.Struct("<QQQQ")
U64 = struct.Struct("<Q")
PAIR = struct.Struct("<QQ")
NAMES = ("left", "center", "right")
INCOMING = {"out_star": (False, False), "in_star": (True, True), "path": (True, False)}
BLOCK = 4096
MAX_RUNS = 96
MAX_SLICE = 65536
SCRATCH_CAP = 256 << 20


def need(test, reason):
    if not test:
        raise ValueError(reason)


def domain_bits(domain):
    if domain is None:
        return 64
    shared, subjects, objects = domain
    need(0 <= shared <= min(subjects, objects) and subjects + objects < 1 << 32, "bad HDT ranges")
    return 32


class Source:
    """SO is already grouped by center after filtering. Each pass authenticates the entire file."""

    def __init__(self, args):
        self.path = args.spo
        self.domain = args.domain
        self.bits = domain_bits(self.domain)
        self.sha = args.sha256
        self.passes = 0
        self.records, tail = divmod(self.path.stat().st_size, TRIPLE.size)
        need(tail == 0, "partial SPO triple")

    def triples(self):
        digest = hashlib.sha256()
        previous = None
        n = 0
        if self.domain:
            shared, subjects, objects = self.domain
        with self.path.open("rb") as f:
            while block := f.read(BLOCK * TRIPLE.size):
                digest.update(block)
                for row in TRIPLE.iter_unpack(block):
                    if previous is not None and row <= previous:
                        raise ValueError("SPO duplicate or order at record " + str(n))
                    previous = row
                    if self.domain:
                        s, p, o = row
                        if not (0 < s <= subjects and p > 0 and
                                (0 < o <= shared or subjects + shared < o <= subjects + objects)):
                            raise ValueError("invalid HDT role at record " + str(n))
                    n += 1
                    yield row
        need(n == self.records, "SPO length changed")
        hexdigest = digest.hexdigest()
        need(self.sha is None or hexdigest == self.sha, "SPO digest mismatch")
        self.sha = hexdigest
        self.passes += 1

    def outgoing(self, predicate):
        for s, p, o in self.triples():
            if p == predicate:
                yield (s << self.bits) | o


def read_run(stream, bits):
    record = U64 if bits == 32 else PAIR
    while block := stream.read(BLOCK * record.size):
        if bits == 32:
            for (pair,) in U64.iter_unpack(block):
                yield pair
        else:
            for center, leaf in PAIR.iter_unpack(block):
                yield (center << 64) | leaf


class Incoming:
    """One sorted run set per distinct incoming predicate. No intermediate product."""

    def __init__(self, directory, source, predicates, chunk):
        self.dir = directory
        self.bits = source.bits
        self.runs = {p: [] for p in predicates}
        self.logical = self.allocated = self.files = 0
        if predicates:
            buffers = {p: [] for p in predicates}
            for s, p, o in source.triples():
                if p in buffers:
                    buf = buffers[p]
                    buf.append((o << self.bits) | s)
                    if len(buf) == chunk:
                        self.flush(p, buf)
            for p, buf in buffers.items():
                if buf:
                    self.flush(p, buf)

    def flush(self, predicate, buf):
        size = len(buf) * (self.bits // 4)
        need(self.files < MAX_RUNS, "too many incoming runs, raise --chunk")
        need(self.logical + size <= SCRATCH_CAP, "scratch logical budget")
        path = self.dir / str(self.files)
        buf.sort()
        with path.open("xb") as f:
            if self.bits == 32:
                values = array("Q", buf)
                need(values.itemsize == 8, "scratch word width")
                if sys.byteorder != "little":
                    values.byteswap()
                values.tofile(f)
            else:
                for i in range(0, len(buf), BLOCK):
                    f.write(b"".join(PAIR.pack(v >> 64, v & ((1 << 64) - 1))
                                     for v in buf[i:i + BLOCK]))
        st = path.stat()
        need(st.st_size == size, "short scratch write")
        self.logical += size
        self.allocated += 512 * st.st_blocks
        need(self.allocated <= SCRATCH_CAP, "scratch allocated budget")
        self.files += 1
        self.runs[predicate].append(path)
        buf.clear()

    def stream(self, predicate):
        with ExitStack() as files:
            readers = [read_run(files.enter_context(path.open("rb")), self.bits)
                       for path in self.runs[predicate]]
            yield from heapq.merge(*readers)


class Reader:
    """One authenticated pass over a binary result, including its EOF."""

    def __init__(self, stream):
        self.stream = stream
        self.sha = hashlib.sha256()
        self.size = os.fstat(stream.fileno()).st_size

    def take(self, n):
        buf = self.stream.read(n)
        need(len(buf) == n, "truncated " + Path(self.stream.name).name)
        self.sha.update(buf)
        return buf

    def end(self):
        need(self.stream.tell() == self.size and self.stream.read(1) == b"", "extra result bytes")
        return dict(bytes=self.size, sha256=self.sha.hexdigest())


def matched(first, second, bits, counters):
    """Drain the whole union, including trailing unmatched centers on either side."""
    left, right = (groupby(stream, lambda value: value >> bits) for stream in (first, second))
    a = next(left, None)
    b = next(right, None)
    while a is not None or b is not None:
        if b is None or a is not None and a[0] < b[0]:
            counters["left_only"] += 1
            a = next(left, None)
        elif a is None or b[0] < a[0]:
            counters["right_only"] += 1
            b = next(right, None)
        else:
            counters["matched"] += 1
            yield a[0], a[1], b[1]
            a = next(left, None)
            b = next(right, None)


def compare_group(cert, group, mask, count, keep, center, side):
    """Consume the exact ordered factor. Only requested slice coordinates survive."""
    selected = {}
    previous = -1
    i = 0
    while i < count:
        part = min(BLOCK, count - i)
        for (actual,) in U64.iter_unpack(cert.take(part * U64.size)):
            encoded = next(group, None)
            if encoded is None or actual <= previous or actual != (encoded & mask):
                raise ValueError(f"wrong {side} factor at center {center}, position {i}")
            previous = actual
            if keep is not None and keep(i):
                selected[i] = encoded & mask
            i += 1
    need(next(group, None) is None, f"short {side} factor at center {center}")
    return selected


def compare(args, source, roles, cert, rows):
    start, limit = args.slice or (0, 0)
    columns = tuple(NAMES.index(k) for k in args.project)
    row = struct.Struct("<" + "Q" * len(columns))
    centers = dict(matched=0, left_only=0, right_only=0)
    count = returned = factors = largest = 0
    mask = (1 << source.bits) - 1
    for center, first, second in matched(*roles, source.bits, centers):
        c, na, nb, reserved = HEADER.unpack(cert.take(HEADER.size))
        need(c == center, f"missing or spurious center, expected {center}, saw {c}")
        need(0 < na <= source.records and 0 < nb <= source.records and reserved == 0,
             f"invalid header at center {center}")
        product = na * nb
        lo, hi = max(0, start - count), min(product, start + limit - count)
        active = lo < hi
        # For rank t in a center, the coordinates are divmod(t, nb).
        # A consecutive slice selects a quotient interval and a cyclic remainder interval.
        keep_a = (lambda i: lo // nb <= i <= (hi - 1) // nb) if active else None
        keep_b = (lambda j: (j - lo) % nb < hi - lo) if active else None
        a = compare_group(cert, first, mask, na, keep_a, center, "A")
        b = compare_group(cert, second, mask, nb, keep_b, center, "B")
        # Both lengths are now independently established by exhaustion of the source groups.
        if active:
            for t in range(lo, hi):
                i, j = divmod(t, nb)
                triple = a[i], center, b[j]
                expected = tuple(triple[k] for k in columns)
                need(row.unpack(rows.take(row.size)) == expected, f"wrong slice row {returned}")
                returned += 1
        count += product
        largest = max(largest, product)
        factors += na + nb
    need(args.count is None or count == args.count, "wrong COUNT")
    need(returned == min(limit, max(0, count - start)), "slice length")
    result = dict(count=count, centers=centers, largest_product=largest, list_entries=factors,
                  certificate=cert.end(), expanded_bytes=count * TRIPLE.size)
    if rows is not None:
        result["slice"] = dict(offset=start, limit=limit, returned=returned,
                               projection=args.project, **rows.end())
    return result


def verify(args):
    need((args.rows is None) == (args.slice is None), "--rows and --slice go together")
    need(args.rows is not None or tuple(args.project) == NAMES, "--project requires a slice")
    need(len(set(args.project)) == len(args.project), "repeated projection variable")
    need(args.slice is None or (min(args.slice) >= 0 and args.slice[1] <= MAX_SLICE), "slice bounds")
    need(args.count is None or args.count >= 0, "negative COUNT")
    need(1 <= args.chunk <= 1 << 20, "chunk bounds")
    need(all(int(bool(args.domain)) <= p < 1 << 64 for p in args.predicates), "predicate range")
    source = Source(args)
    query = tuple(zip(args.predicates, INCOMING[args.shape], strict=True))
    needed = {p for p, reverse in query if reverse}
    with TemporaryDirectory(dir=args.scratch, prefix="rectpair-") as directory, ExitStack() as stack:
        incoming = Incoming(Path(directory), source, needed, args.chunk)
        roles = [incoming.stream(p) if reverse else source.outgoing(p) for p, reverse in query]
        for stream in roles:
            stack.callback(stream.close)
        cert = Reader(stack.enter_context(args.cert.open("rb")))
        rows = Reader(stack.enter_context(args.rows.open("rb"))) if args.rows else None
        result = compare(args, source, roles, cert, rows)
        need(source.passes == int(bool(needed)) + sum(not reverse for _, reverse in query),
             "incomplete source coverage")
        return dict(status="verified", shape=args.shape, predicates=args.predicates, domain=args.domain,
                    count_checked=args.count is not None, source=dict(records=source.records,
                    sha256=source.sha, pin_checked=args.sha256 is not None, passes=source.passes),
                    scratch=dict(runs=incoming.files, peak_bytes=incoming.logical,
                                 peak_allocated_bytes=incoming.allocated, chunk=args.chunk), **result)


def options(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("spo", "cert"):
        cli.add_argument("--" + flag, required=True, type=Path)
    cli.add_argument("--shape", required=True, choices=tuple(INCOMING))
    cli.add_argument("--predicates", type=int, nargs=2, required=True, metavar=("A", "B"))
    cli.add_argument("--domain", type=int, nargs=3, metavar=("SHARED", "SUBJECTS", "OBJECTS"))
    cli.add_argument("--sha256", help="independently recorded digest of the SPO file")
    cli.add_argument("--count", type=int, help="reported exact bag cardinality")
    cli.add_argument("--slice", type=int, nargs=2, metavar=("OFFSET", "LIMIT"))
    cli.add_argument("--rows", type=Path, help="LE u64 rows for the requested slice")
    cli.add_argument("--project", nargs="+", choices=NAMES, default=NAMES)
    cli.add_argument("--scratch", type=Path, help="existing directory for private temporary runs")
    cli.add_argument("--chunk", type=int, default=262144, help="sort rows per incoming predicate")
    return cli.parse_args(argv)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(json.dumps(verify(options()), sort_keys=True))
    except (ValueError, OSError, struct.error) as exc:
        print(json.dumps(dict(status="rejected", reason=str(exc)), sort_keys=True))
        raise SystemExit(1)
