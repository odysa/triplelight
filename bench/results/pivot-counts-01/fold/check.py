"""Cross-check complete TLPIVOT1 moments against one or more TLGRAM01 sidecars."""

import argparse
from array import array
from bisect import bisect_right
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from struct import unpack, calcsize
import sys


LIMIT = (1 << 64) - 1
ANCHORS = (0, 1, 2, 3, 4, 6)
COMMON = set("kind triples complete tracked file_bytes scanned_spo scanned_osp "
             "examined_predicates peak_touched_features pivots matrix_bytes".split())
FIELDS = {
    "summary": COMMON | {"cap", "bits", "cells", "other"},
    "gram": COMMON | set("threshold core_mib core_bytes diagonal_products explicit_pairs deferred_pairs "
                         "deferred_pivots deferred_features matrix_nonzero posting_bytes".split()),
}


class Reject(Exception):
    """Only fixed strings from this program may reach the result channel."""


def need(condition, reason):
    if not condition:
        raise Reject(reason)


def bounded(path, limit, pin=None):
    with Path(path).open("rb") as src:
        need(stat.S_ISREG(os.fstat(src.fileno()).st_mode), "expected regular file")
        data = src.read(limit + 1)
    need(0 < len(data) <= limit, "small file size")
    need(pin is None or sha256(data).hexdigest() == pin, "metadata commitment")
    return data


def report(path, kind, pin):
    def unique(items):
        obj = dict(items)
        need(len(obj) == len(items), "duplicate metadata field")
        return obj

    raw = bounded(path, 2 << 20, pin)
    need(raw.endswith(b"\n") and raw.count(b"\n") == 1 and b"\r" not in raw, "metadata record count")
    obj = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
    need(type(obj) is dict and obj.keys() == FIELDS[kind] and obj["kind"] == kind
         and obj["complete"] is True, "metadata schema")
    for key, value in obj.items():
        if key not in ("kind", "complete", "tracked", "cells"):
            need(type(value) is int and 0 <= value < 1 << 128, "metadata integer")
    tracked = obj["tracked"]
    need(type(tracked) is list and len(tracked) <= 16384 and
         all(type(row) is list and len(row) == 2 and all(type(i) is int for i in row)
             for row in tracked), "census shape")
    if kind == "summary":
        need(type(obj["cells"]) is list and all(type(n) is int for n in obj["cells"]), "population shape")
    return obj


class Reader:
    """Finite stream. Hash each 64 KiB window once, stopping before the footer."""

    def __init__(self, stream, maximum, size):
        self.stream = stream
        self.meta = os.fstat(stream.fileno())
        need(stat.S_ISREG(self.meta.st_mode) and 32 < self.meta.st_size == size <= maximum,
             "sidecar length")
        self.left = size - 32
        self.buf = b""
        self.index = 0
        self.sha = sha256()

    def remaining(self):
        return self.left + len(self.buf) - self.index

    def refill(self):
        need(self.left > 0, "truncated body")
        data = self.stream.read(min(self.left, 65536))
        need(data, "short read")
        self.sha.update(data)
        self.buf, self.index = data, 0
        self.left -= len(data)

    def fields(self, fmt):
        n = calcsize(fmt)
        if self.index + n > len(self.buf):
            tail = self.buf[self.index:]
            self.refill()
            self.buf = tail + self.buf
        self.index += n
        need(self.index <= len(self.buf), "truncated record")
        return unpack(fmt, self.buf[self.index-n:self.index])

    def var(self):
        value = shift = 0
        while True:
            if self.index == len(self.buf):
                self.refill()
            b = self.buf[self.index]
            self.index += 1
            if (shift == 126 and b > 3) or (shift and not b):
                raise Reject("noncanonical or overflowing varint")
            value |= (b & 127) << shift
            if b < 128:
                return value
            shift += 7

    def finish(self, pin):
        need(not self.remaining(), "trailing payload")
        checksum = self.stream.read(32)
        need(checksum == self.sha.digest() and not self.stream.read(1), "body commitment")
        self.sha.update(checksum)
        need(pin is None or self.sha.hexdigest() == pin, "sidecar commitment")
        after = os.fstat(self.stream.fileno())
        need((self.meta.st_size, self.meta.st_mtime_ns) == (after.st_size, after.st_mtime_ns),
             "sidecar changed")


def census(src, meta, count, triples):
    need(count <= 16384 and count == len(meta["tracked"]) == meta["examined_predicates"],
         "predicate count")
    need(meta["triples"] == meta["scanned_spo"] == meta["scanned_osp"] == triples, "scan totals")
    seen = set()
    labels = []
    previous = None
    for pair in meta["tracked"]:
        label, mass = src.fields("<QQ")
        rank = (-mass, label)
        need(mass > 0 and label not in seen and (previous is None or rank > previous)
             and pair == [label, mass], "census order or metadata")
        previous = rank
        seen.add(label)
        labels.append((label, mass))
    need(sum(n for _, n in labels) == triples, "incomplete census")
    return labels


def balanced(mass, count):
    """Minimum square sum for a fixed sum and population."""
    if not count:
        need(not mass, "mass on empty support")
        return 0
    base, extra = divmod(mass, count)
    return count * base * base + extra * (2 * base + 1)


def degrees(s, total, maximum, square, attained=True):
    """Necessary integer moment bounds. An attained maximum consumes one observation."""
    if not s:
        need(not total and not square and not attained, "missing support")
        return
    need(0 < s <= total <= maximum * s and (square - total) % 2 == 0, "degree mass or parity")
    if attained:
        need(total >= maximum + s - 1, "unattainable maximum")
        minimum = maximum**2 + balanced(total - maximum, s - 1)
    else:
        minimum = balanced(total, s)
    if maximum == 1:
        upper = s
    else:
        fill, rest = divmod(total - s, maximum - 1)
        upper = s + fill * (maximum**2 - 1) + rest * (rest + 2)
    need(minimum <= square <= upper, "degree square bounds")


def pair_bounds(support, population, peak):
    """Bound sum of choose(width, 2) by spreading incidence and nesting supports."""
    count = sum(support)
    need(count <= peak * population, "width exceeds reported maximum")
    low = (balanced(count, population) - count) // 2
    high = min(sum(i * n for i, n in enumerate(sorted(support, reverse=True))),
               count * (peak - 1) // 2)
    return low, high


@dataclass(repr=False)
class Fold:
    identity: bytes
    labels: list
    triples: int
    pivots: int
    peak: int
    supports: list
    maxima: list
    squares: list
    lower: list
    upper: list
    entries: int
    population: list
    presence: list
    universal: list
    occupied_slots: list
    universal_slots: list
    weights: tuple

    def relations(self, available, untouched):
        """Count guaranteed strict zeros and positives with one transient row."""
        excluded = required = 0
        for i, mask in enumerate(self.presence):
            active = available & mask
            possible = forced = 0
            while active:
                bit = active & -active
                cell = bit.bit_length() - 1
                active -= bit
                possible |= self.occupied_slots[cell]
                if untouched & bit:
                    forced |= (self.occupied_slots[cell] if self.universal[i] & bit
                               else self.universal_slots[cell])
            left = (1 << i) - 1
            excluded += i - (possible & left).bit_count()
            required += (forced & left).bit_count()
        return excluded, required


def constraints(population, cells, peak, weights, bits):
    # The five invariants are product count, out², in², out*in and a weighted square.
    low, high = [0] * 5, [0] * 5
    possible_peak = 0
    for number, (n, items) in enumerate(zip(population, cells, strict=True)):
        if not n:
            need(not items, "nonempty moment in empty cell")
            continue
        role = number >> bits
        for b, slot in enumerate(ANCHORS[:bits]):
            need(items.get(slot, (0,))[0] == (n if number & (1 << b) else 0), "presence mask")
        possible_peak = max(possible_peak, len(items))
        supports = [v[0] for v in items.values()]
        lo, hi = pair_bounds(supports, n, peak)
        low[0] += lo
        high[0] += hi
        masses, limits = [], []
        for side, idx in ((0, 1), (1, 2), (None, 4)):
            amount = bound = square = incidence = 0
            for slot, (s, total, maximum, q) in items.items():
                if side is not None and slot % 2 != side:
                    continue
                w = weights[slot] if side is None else 1
                amount += total * w
                bound += maximum * w
                square += q * w * w
                incidence += s
            if side is not None:
                need(incidence == 0 if role == 1 - side else incidence >= n, "role population")
            masses.append(amount)
            limits.append(bound)
            low[idx] += max(square, balanced(amount, n))
            high[idx] += min(bound * amount, peak * square)
        low[3] += masses[0] + masses[1] - n if role == 2 else 0
        high[3] += min(masses[0] * limits[1], masses[1] * limits[0])
    need(peak <= min(len(weights), possible_peak), "peak or empty census")
    return low, high


def moment(paths, bits=6, identity=None, pins=(None, None), coefficients=None):
    path, build = paths
    meta = report(build, "summary", pins[1])
    with Path(path).open("rb") as inp:
        src = Reader(inp, 270 << 20, meta["file_bytes"])
        magic, key, triples, cap, flags, count = src.fields("<8s32sQHBH")
        need(magic == b"TLPIVOT1" and (identity is None or key == identity), "moment identity")
        need(count <= cap == meta["cap"] <= 16384 and 0 <= bits == flags == meta["bits"] <= 6
             and meta["other"] == 0, "incomplete or incompatible moments")
        labels = census(src, meta, count, triples)
        width = 2 * count
        if coefficients is None:
            weights = tuple(range(1, width + 1))
        else:
            raw = bounded(coefficients, 4 * width)
            need(len(raw) == 4 * width, "probe dimensions")
            weights = tuple(n + 1 for n in unpack(f"<{width}I", raw))
        population = [src.fields("<Q")[0] for _ in range(3 << bits)]
        pivots = sum(population)
        need(meta["cells"] == population and meta["pivots"] == pivots <= min(LIMIT, 2 * triples)
             and meta["matrix_bytes"] == 48 * len(population) * (width + 2), "moment dimensions")
        entries, = src.fields("<I")
        compact = triples < 1 << 32
        need(entries <= width * len(population) and src.remaining() == entries * (24 if compact else 44),
             "sparse moment length")
        supports, masses, maxima, squares = ([0] * width for _ in range(4))
        peak = meta["peak_touched_features"]
        presence, universal = [0] * width, [0] * width
        occupied_slots, universal_slots = [0] * len(population), [0] * len(population)

        def rows():
            current, items = 0, {}
            last = -1
            for _ in range(entries):
                if compact:
                    at, support, total, max_degree, q = src.fields("<IIIIQ")
                else:
                    at, support, total, max_degree, lo, hi = src.fields("<IQQQQQ")
                    q = lo + (hi << 64)
                cell, slot = divmod(at, width + 2)
                need(last < at and cell < len(population) and slot < width, "sparse index or OTHER")
                last = at
                need(0 < support <= population[cell], "cell support")
                degrees(support, total, max_degree, q)
                while current < cell:
                    yield items
                    current, items = current + 1, {}
                items[slot] = (support, total, max_degree, q)
                presence[slot] |= 1 << cell
                occupied_slots[cell] |= 1 << slot
                if support == population[cell]:
                    universal[slot] |= 1 << cell
                    universal_slots[cell] |= 1 << slot
                supports[slot] += support
                masses[slot] += total
                maxima[slot] = max(maxima[slot], max_degree)
                squares[slot] += q
            while current < len(population):
                yield items
                current, items = current + 1, {}

        low, high = constraints(population, rows(), peak, weights, bits)
        src.finish(pins[0])
    need(masses == [n for _, n in labels for _ in range(2)], "directional totals")
    return Fold(key, labels, triples, pivots, peak, supports, maxima, squares, low, high, entries,
                population, presence, universal, occupied_slots, universal_slots, weights)


class Deferred:
    """Per-row sums, never a posting list or matrix of feature pairs."""

    def __init__(self, n, fold, limit):
        triples = fold.triples
        small = triples < 1 << 32
        self.weights = fold.weights
        wide = 2 * triples * max(self.weights, default=0) > LIMIT
        self.bytes = n * (4 + (8 if small else 16) + 8 + 8 * wide)
        need(self.bytes <= limit << 20, "deferred row state budget")
        self.flags = bytearray(n)
        self.allowed = bytearray(n)
        self.remaining = fold.population[:]
        self.flag_count = len(self.remaining) // 3
        self.flag_bits = self.flag_count.bit_length() - 1
        self.widths = array("H", [0]) * n
        self.sides = [array("I" if small else "Q", [0]) * n for _ in range(2)]
        self.rank = array("Q", [0]) * n
        self.high = array("Q", [0]) * n if wide else None

    def finish_prefix(self, fold):
        # Seven leading slots contain all six possible anchor bits. Until
        # slot 6 is known retain their raw presence as a one-byte prefix.
        if not self.widths:
            return
        anchors = ANCHORS[:self.flag_bits]
        lookup = []
        for prefix in range(128):
            code = sum(1 << i for i, k in enumerate(anchors) if prefix & (1 << k))
            cells = -1
            for i, mask in enumerate(fold.presence[:7]):
                if prefix & (1 << i):
                    cells &= mask
            lookup.append((code, self.roles(code, cells)))
        for row, prefix in enumerate(self.flags):
            self.flags[row], self.allowed[row] = lookup[prefix]

    def roles(self, code, mask):
        return sum(1 << r for r in range(3) if mask & (1 << (r * self.flag_count + code)))

    def add(self, row, slot, degree, roles):
        if slot < 7:
            self.flags[row] |= 1 << slot
        else:
            self.allowed[row] &= roles[self.flags[row]]

        self.widths[row] += 1
        self.sides[slot % 2][row] += degree
        weight = self.rank[row] + degree * self.weights[slot]
        if weight > LIMIT:
            need(self.high is not None, "row mass overflow")
            self.high[row] += weight >> 64
        self.rank[row] = weight & LIMIT

    def complete(self, threshold, peak, meta):
        features = pairs = out = incoming = cross = rank = 0
        if self.widths:
            need(min(self.widths) > threshold and max(self.widths) == peak, "deferred widths")
        for row, k in enumerate(self.widths):
            a, b = self.sides[0][row], self.sides[1][row]
            role = 2 if a and b else int(not a)
            need(self.allowed[row] & (1 << role), "incompatible deferred features")
            cell = role * self.flag_count + self.flags[row]
            self.remaining[cell] -= 1
            need(self.remaining[cell] >= 0, "deferred population")
            w = self.rank[row]
            if self.high is not None:
                w += self.high[row] << 64
            features += k
            pairs += k * (k - 1) // 2
            out += a * a
            incoming += b * b
            cross += a * b
            rank += w * w
        need((features, pairs) == (meta["deferred_features"], meta["deferred_pairs"]),
             "deferred work")
        return [pairs, out, incoming, cross, rank]


def columns(src, fold, meta, rows):
    width = len(fold.squares)
    mass = [n for _, n in fold.labels for _ in range(2)]
    support = fold.supports[:]
    squares = fold.squares[:]
    total_bytes = capacity = 0
    n = len(rows.widths)
    for i in range(width):
        need(src.var() == squares[i], "folded diagonal")
        start = src.remaining()
        roles = None
        previous = count = size = jumps = used = 0
        attained = False
        while True:
            tag = src.var()
            if tag == 0:
                break
            previous += (tag + 1) >> 1
            need(1 <= previous <= n, "posting row")
            degree = 1 if tag & 1 else src.var()
            need((tag & 1 or degree > 1) and degree <= fold.maxima[i], "posting degree")
            if i >= 7 and roles is None:
                roles = bytes(rows.roles(code, fold.presence[i]) for code in range(rows.flag_count))
            rows.add(previous - 1, i, degree, roles)
            support[i] -= 1
            mass[i] -= degree
            squares[i] -= degree * degree
            attained |= degree == fold.maxima[i]
            # Reserve 20 bytes before each append and a 16-byte jump every 256 postings.
            if size - used < 20:
                size += max(64, size // 2)
            used = start - src.remaining()
            count += 1
            if count % 256 == 0 and count // 256 > jumps:
                jumps += max(4, jumps // 2)
        if i + 1 == min(7, width):
            rows.finish_prefix(fold)
        degrees(support[i], mass[i], fold.maxima[i], squares[i], not attained)
        capacity += size + 16 * jumps
        total_bytes += used
    need(total_bytes == meta["posting_bytes"]
         and sum(support) + meta["deferred_features"] == sum(fold.supports), "posting totals")
    return support, mass, squares, capacity


def triangle(src, fold, residual, remaining, maxwidth, meta):
    support, mass, squares, _ = residual
    population = sum(remaining)
    available = untouched = 0
    for cell, n in enumerate(remaining):
        if n:
            available |= 1 << cell
            if n == fold.population[cell]:
                untouched |= 1 << cell
    _, forced = fold.relations(available, untouched)
    possible, full = fold.presence, fold.universal
    width = len(support)
    lo, hi = pair_bounds(support, population, maxwidth)
    pairs = meta["explicit_pairs"]
    need(lo <= pairs <= hi and all(0 <= s <= population for s in support), "explicit work")
    count = src.var()
    need(count == meta["matrix_nonzero"] <= min(pairs, width * (width - 1) // 2), "strict cell count")
    by_support = sorted(support)
    # Two supports summing to more than the population must overlap.
    required = sum(len(support) - bisect_right(by_support, population - s, i + 1)
                   for i, s in enumerate(by_support))
    out = sum(squares[::2])
    incoming = sum(squares[1::2])
    weights = fold.weights
    rank = sum(w * w * x for w, x in zip(weights, squares, strict=True))
    cross = key = products = 0
    tiles = set()
    maxima = fold.maxima
    for _ in range(count):
        gap = src.var()
        key += gap
        need(gap and key < width * width, "strict cell gap")
        i, j = divmod(key, width)
        value = src.var()
        need(j < i and value and support[i] and support[j], "strict cell index")
        need(possible[i] & possible[j] & available, "incompatible explicit features")
        if ((full[i] & possible[j]) | (full[j] & possible[i])) & untouched:
            forced -= 1
        minimum = support[i] + support[j] - population
        if minimum > 0:
            required -= 1
        need(minimum <= value <= min(mass[i] * maxima[j], mass[j] * maxima[i])
             and value * value <= squares[i] * squares[j], "strict cell product")
        products += value
        if (i ^ j) & 1:
            cross += value
        elif i & 1:
            incoming += 2 * value
        else:
            out += 2 * value
        rank += 2 * weights[i] * weights[j] * value
        tiles.add((i // 64, j // 64))
    need(not forced and not required and pairs <= products and bool(count) == bool(pairs), "missing strict products")
    tile_rows = (width + 63) // 64
    memory = tile_rows * 16 + tile_rows * (tile_rows + 1) // 2 * 24
    for a, b in tiles:
        bound = fold.labels[32 * a][1] * fold.labels[32 * b][1]
        memory += 4096 * next(size for size in (1, 2, 4, 8, 16) if bound < 1 << (8 * size))
    need(memory == meta["matrix_bytes"], "tile memory")
    return [pairs, out, incoming, cross, rank]


def gram(spec, fold, state=384, pins=(None, None)):
    cutoff, core, path, build = spec
    cutoff, core = int(cutoff), int(core)
    meta = report(build, "gram", pins[1])
    width = len(fold.supports)
    with Path(path).open("rb") as inp:
        src = Reader(inp, 8 << 30, meta["file_bytes"])
        magic, key, triples, t, budget, count, n = src.fields("<8s32sQHHHQ")
        need(magic == b"TLGRAM01" and key == fold.identity and triples == fold.triples, "Gram identity")
        need(0 <= t == cutoff == meta["threshold"] <= 32768
             and 1 <= budget == core == meta["core_mib"] <= 4096, "wrong treatment")
        need(census(src, meta, count, triples) == fold.labels, "census mismatch")
        need(meta["pivots"] == fold.pivots and meta["peak_touched_features"] == fold.peak
             and meta["diagonal_products"] == sum(fold.supports), "pivot or support totals")
        need(n == meta["deferred_pivots"] <= fold.pivots and bool(n) == (0 < t < fold.peak)
             and n * (t + 1) <= src.remaining() and n * t + fold.pivots <= sum(fold.supports),
             "deferred dimensions")
        rows = Deferred(n, fold, state)
        residual = columns(src, fold, meta, rows)
        left = rows.complete(t, fold.peak, meta)
        right = triangle(src, fold, residual, rows.remaining, min(t or width, fold.peak), meta)
        src.finish(pins[0])
    cost = meta["matrix_bytes"] + width * 104 + residual[3] + 2 * n
    need(cost == meta["core_bytes"] <= core << 20, "core charge")
    projections = [a + b for a, b in zip(left, right, strict=True)]
    need(all(lo <= x <= hi for lo, x, hi in zip(fold.lower, projections, fold.upper, strict=True)),
         "moment conservation bounds")
    audit = {k: meta[k] for k in ("threshold", "core_mib", "core_bytes", "matrix_bytes",
                                   "file_bytes", "posting_bytes", "matrix_nonzero", "explicit_pairs",
                                   "deferred_pairs", "deferred_pivots", "deferred_features")}
    audit["verifier_row_bytes"] = rows.bytes
    return audit, projections


def verify(args):
    identity = None
    if args.manifest:
        identity = sha256(bounded(args.manifest, 1024)).digest()
    if args.identity is not None:
        need(re.fullmatch("[0-9a-f]{64}", args.identity), "invalid manifest pin")
        expected = bytes.fromhex(args.identity)
        need(identity is None or identity == expected, "manifest pin")
        identity = expected
    need(0 <= args.state_mib <= 4096, "row budget range")
    need(not args.coefficients or len(args.gram) >= 2, "coefficient comparison requires two arms")
    need(args.moment_only or args.gram, "missing Gram arm")
    need(not args.moment_only or not args.gram, "contradictory mode")
    pins = args.gram_sha256 if args.gram_sha256 is not None else [(None, None)] * len(args.gram)
    need(len(pins) == len(args.gram), "Gram pin count")
    fold = moment(args.moment, args.bits, identity, args.moment_sha256, args.coefficients)
    excluded, required = fold.relations(-1, -1)
    result = dict(ok=True, disjoint_pairs=excluded, forced_pairs=required, triples=fold.triples,
                  probe="supplied" if args.coefficients else "rank", pivots=fold.pivots, peak=fold.peak,
                  predicates=len(fold.labels), sparse_entries=fold.entries,
                  diagonal_slots=len(fold.squares), diagonal_sum=sum(fold.squares),
                  diagonal_products=sum(fold.supports), pair_count_bounds=[fold.lower[0], fold.upper[0]],
                  manifest_bound=identity is not None, moment_pinned=args.moment_sha256[0] is not None,
                  gram_pinned=args.gram_sha256 is not None, arms=[])
    reference = None
    for spec, pin in zip(args.gram, pins, strict=True):
        audit, projections = gram(spec, fold, args.state_mib, pin)
        need(reference is None or reference == projections, "cross-arm conservation")
        reference = projections
        result["arms"].append(audit)
    if reference is not None:
        pairs, out, incoming, cross, _ = reference
        result.update(strict_products=pairs, outgoing_square=out, incoming_square=incoming,
                      cross_mass=cross, all_feature_square=out + incoming + 2 * cross,
                      cross_arm_checked=len(args.gram) > 1)
    return result


class Options(argparse.ArgumentParser):
    def error(self, message):
        raise Reject("invalid arguments")


def main(argv=None):
    parser = Options(description=__doc__, allow_abbrev=False)
    parser.add_argument("--moment", nargs=2, required=True, metavar=("BIN", "JSONL"))
    parser.add_argument("--bits", type=int, default=6)
    parser.add_argument("--moment-only", action="store_true", help="check and fold the prior artifact alone")
    parser.add_argument("--gram", action="append", nargs=4, default=[],
                        metavar=("CUTOFF", "CORE_MIB", "BIN", "JSONL"))
    parser.add_argument("--manifest", metavar="FILE")
    parser.add_argument("--coefficients", metavar="FILE", help="one fresh four-byte weight per slot")
    parser.add_argument("--identity", metavar="SHA256", help="trusted SHA-256 of the manifest bytes")
    parser.add_argument("--moment-sha256", nargs=2, default=(None, None), metavar=("BIN", "JSONL"))
    parser.add_argument("--gram-sha256", action="append", nargs=2, metavar=("BIN", "JSONL"))
    parser.add_argument("--state-mib", type=int, default=384, help="cap on deferred-row array payload")
    try:
        result = verify(parser.parse_args(argv))
    except Reject as err:
        result = dict(ok=False, error=str(err))
    except (OSError, UnicodeError, ValueError, TypeError, ArithmeticError, MemoryError, RecursionError):
        result = dict(ok=False, error="unreadable or malformed input")
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
