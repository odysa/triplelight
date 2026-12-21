"""A common reversible literal code that can grow without rewriting past IDs."""

from collections import Counter
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

from . import role_guard_cases as cases
from . import role_guard_prices as guard
from . import role_packed as packed
from .role_costs import require
from .role_prices import digest

PIN = "9f8dbeeff4d35b44f00bc78e43a7f2d11fb48527f330e4bfe28fe56b47fa3ff4"
PACKET = packed.PACKET.with_name("literal-domains.json")
SPO = struct.Struct("<QQQ")
WORD = 1 << 64
SHAPES = ("native", "last", "upper", "wide", "echo", "unit")


class Code:
    """The empty request has no reference. A lookup never publishes coordinates."""

    def __init__(self, bits, *, positions=False):
        require(0 <= bits <= 64, "width")
        self.limit = bits
        self.positions = positions
        self.origin = None
        self.columns = []
        self.mask = 0

    def encode(self, x, *, add=False):
        require(0 <= x < WORD, "ID outside u64")
        if self.origin is None:
            if not add:
                return None
            self.origin = x
        y = x ^ self.origin
        left = self.limit-len(self.columns)
        if self.positions and (y & ~self.mask).bit_count() > left:
            return None
        value = 0
        for i, row in enumerate(self.columns):
            if y & (1 << (row.bit_length()-1)):
                y ^= row
                value |= 1 << i
        while y:
            if not add or len(self.columns) == self.limit:
                return None
            column = 1 << (y.bit_length()-1) if self.positions else y
            value |= 1 << len(self.columns)
            self.columns.append(column)
            self.mask |= column
            y ^= column
        return value

    def decode(self, value):
        require(self.origin is not None and 0 <= value < 1 << len(self.columns), "unknown code")
        x = self.origin
        while value:
            bit = value.bit_length()-1
            x ^= self.columns[bit]
            value ^= 1 << bit
        return x


def relabel(values, kind):
    """Order-preserving endpoint renamings on the stated domains."""
    n = len(values)
    require(0 < n <= 1 << 21 and kind in SHAPES, "unsupported census")
    if kind == "echo":
        return [i | (i << 21) | (i << 42) for i in range(n)]
    if kind == "unit":
        return [(i << 32) | (1 << i if i < 32 else 0) for i in range(n)]
    cut = dict(native=n, last=n-1, upper=n//2, wide=0)[kind]
    return [x | (1 << 32 if i >= cut else 0) for i, x in enumerate(values)]


def quote(values):
    free = Code(64)
    variable = outside = 0
    last = -1
    first_miss = None
    for i, x in enumerate(values):
        require(x > last, "order changed")
        last = x
        variable |= x ^ values[0]
        outside += int(bool(x & 0x0fff_ffff_f000_0000))
        code = free.encode(x, add=True)
        require(code is not None and free.decode(code) == x, "lost term")
        if first_miss is None and code >= 1 << 32:
            first_miss = i+1
    return [outside, variable.bit_count(), len(free.columns), first_miss]


def sources(root):
    """One copy per distinct endpoint alphabet. Verify all registered checksums."""
    snapshots = json.loads(guard.LEDGER.read_bytes())["panels"]
    unique = set()
    for graph, _, label, *_ in guard.inputs():
        name = guard.SNAPSHOTS[graph]
        if name not in unique:
            raw = (root / ("l4-"+name) / "rows.bin").read_bytes()
            require(digest(raw) == snapshots[label]["rows_sha256"], "different graph")
            yield name, raw
            unique.add(name)
    with TemporaryDirectory() as directory:
        p = Path(directory) / "extra"
        tests = cases.save(p)
        require(tests == json.loads(guard.PACKET.read_bytes())["fixtures"], "guard fixtures")
        for case in tests:
            yield case, (p/case/"rows.bin").read_bytes()
    for name, arm, source, _ in guard.role_seed.fixtures():
        if arm == "role":
            yield name.removeprefix("role-"), source.read_bytes()
    tiny = json.loads(guard.role_seed_alias.PIN.read_bytes())
    for name, row in tiny["cases"].items():
        raw = b"".join(SPO.pack(*triple) for triple in row["triples"])
        require(digest(raw) == row["rows_sha256"], "tiny case changed")
        yield name, raw


def generate(root):
    records = {}
    for name, raw in sources(root):
        print(name, file=sys.stderr)
        ids = set()
        for s, _, o in SPO.iter_unpack(raw):
            ids.add(s)
            ids.add(o)
        values = sorted(ids)
        require(name not in records, "repeated input")
        trials = {k: quote(relabel(values, k)) for k in SHAPES}
        records[name] = dict(rows=digest(raw), n=len(values), trials=trials)
    return dict(packed=PIN, fields=["outside", "positions", "rank", "first_miss"], data=records)


def unit_rank(n):
    if n <= 33:
        return n-1
    if n <= 64:
        return 32+(n-33).bit_length()
    return 32+(6 if n <= 96 else (n-1).bit_length())


def validate(n, trials):
    require(0 < n <= 1 << 21 and set(trials) == set(SHAPES), "invalid alphabet")
    lowest = (n-1).bit_length()
    outside, width, rank, _ = trials["native"]
    require(outside == 0 and width <= 24, "legacy domain changed")
    for kind, (large, active, r, miss) in trials.items():
        require(0 <= large <= n and lowest <= r <= min(active, n-1) and active <= 64,
                "inconsistent width")
        require((r <= 32 and miss is None) or (r > 32 and 34 <= miss <= n), "incorrect spill")
        if kind in ("last", "upper"):
            expected = 1 if kind == "last" else (n+1)//2
            require(large == expected and active == width+int(n > 1) and rank <= r <= rank+1,
                    "suffix cost")
    require(trials["wide"] == [n, width, rank, None], "translation cost")
    require(trials["echo"] == [n-1, 3*lowest, lowest, None], "echo rank")
    require(trials["unit"] == [n-1, lowest + min(n, 32)*int(n>1),
                              unit_rank(n), 34 if n > 33 else None], "unit rank")


def verify(packet):
    raw = packed.PACKET.read_bytes()
    require(packet["packed"] == PIN == digest(raw) and
            packet["fields"] == ["outside", "positions", "rank", "first_miss"],
            "wrong packing source")
    previous = json.loads(raw)
    packed.verify(previous)
    ledger = json.loads(guard.LEDGER.read_bytes())["panels"]
    expected = {}
    for graph, _, label, *_ in guard.inputs():
        name = guard.SNAPSHOTS[graph]
        expected[label] = name, ledger[label]["rows_sha256"]
    for name, identities in guard.role_seed.fixture_keys().items():
        for arm in ("role", "joint"):
            if arm+"-"+name in previous["extras"]:
                expected[arm+"-"+name] = name, identities["rows.bin"]
    tiny = json.loads(guard.role_seed_alias.PIN.read_bytes())
    for name, row in tiny["cases"].items():
        for arm in ("role", "joint"):
            expected[arm+"-"+name] = name, row["rows_sha256"]
    with TemporaryDirectory() as directory:
        root = Path(directory)/"extras"
        for name in cases.save(root):
            for arm in ("role", "joint"):
                expected[arm+"-"+name] = name, digest((root/name/"rows.bin").read_bytes())
    require(set(packet["data"]) == {name for name, _ in expected.values()}, "domain set")
    require(expected.keys() == previous["panels"].keys() | previous["extras"].keys(), "panel set")
    for label, (name, checksum) in expected.items():
        row = packet["data"][name]
        rows = previous["panels"] if label in previous["panels"] else previous["extras"]
        require(checksum == row["rows"] and
                all(common["terms"] == row["n"] for common, _ in packed.decode(rows[label]).values()),
                "alphabet mismatch")
    totals = {kind: Counter() for kind in SHAPES}
    for row in packet["data"].values():
        validate(row["n"], row["trials"])
        for kind, (_, active, rank, _) in row["trials"].items():
            totals[kind].update(n=1, coordinates=int(active <= 32), affine=int(rank <= 32))
    return totals


if __name__ == "__main__":
    if len(sys.argv) == 2:
        result = generate(Path(sys.argv[1]))
        verify(result)
    else:
        result = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(result, sort_keys=True, indent=2))
