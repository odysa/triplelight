"""Enumerate the rank-only schedules and pack shared comparison subtrees."""

from collections import Counter
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from . import role_regret as model
from .role_costs import require
from .role_prices import digest


SOURCE = Path(__file__).with_suffix(".rs")
CASES = ("free", "fixed", "safe", "anchored")


class Pool:
    """Store one unsigned root per span pair and one record per distinct subtree."""

    def __init__(self):
        self.roots = []
        self.series = bytearray()
        self.codes = {}
        self.nodes = [(0, 0, 0)]

    def register(self, plan):
        def intern(pos, size):
            if size == 0:
                return 0
            left = plan[pos]
            a = intern(pos+1, left)
            b = intern(pos+left+1, size-left-1)
            key = left, a, b
            if key not in self.codes:
                self.codes[key] = len(self.nodes)
                self.nodes.append(key)
            return self.codes[key]

        self.series.extend(plan)
        self.roots.append(intern(0, len(plan)))

    def encode(self):
        limit = len(self.nodes)
        require(limit <= 65536, "two-byte address exhausted")
        word = bytearray()
        for root in self.roots:
            word.extend(struct.pack("<H", root))
        for pivot, x, y in self.nodes:
            if limit <= 4096:
                word.extend(struct.pack("<I", pivot | (x << 8) | (y << 20)))
            else:
                word.extend(struct.pack("<BHH", pivot, x, y))
        return bytes(word)

    def audit(self):
        packed = self.encode()
        head = 2*len(self.roots)
        stride = 4 if len(self.nodes) <= 4096 else 5
        output = bytearray()

        def emit(i):
            if not i:
                return
            pos = head+stride*i
            if stride == 4:
                v, = struct.unpack_from("<I", packed, pos)
                left, a, b = v & 255, (v >> 8) & 4095, v >> 20
            else:
                left, a, b = struct.unpack_from("<BHH", packed, pos)
            output.append(left)
            emit(a)
            emit(b)

        for slot in range(0, head, 2):
            index, = struct.unpack_from("<H", packed, slot)
            emit(index)
        require(output == self.series, "subtree round trip")
        return dict(roots=len(self.roots), root_bytes=head, nodes=len(self.codes), stride=stride,
                    raw=len(output), raw_sha256=digest(output), shared=len(packed),
                    shared_sha256=digest(packed))


def independent():
    with TemporaryDirectory() as directory:
        binary = Path(directory)/"intervals"
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings",
                        "-C", "overflow-checks=yes", SOURCE, "-o", binary], check=True)
        rows = subprocess.check_output([binary])
    require(len(rows) == 8001*4, "missing cells")
    return rows


def audit(check):
    pools = {name: Pool() for name in CASES}
    counts = {name: Counter() for name in CASES}
    counts["clipped"] = Counter()
    special = []
    offset = 0
    for n in range(3, 129):
        for m in range(3, n+1):
            require(offset == 4*((n-3)*(n-2)//2+m-3), "offset changed")
            prices = {}
            for i, name in enumerate(CASES):
                value, plan = model.choose(n, m, i % 2 == 1, i > 1)
                pools[name].register(plan)
                counts[name][value] += 1
                prices[name] = value
                require(value == check[offset+i], (n, m, name, value, check[offset+i]))
            offset += 4
            if prices["free"] == 2:
                special.append([n, m])
            a, b = model.contracts(n, m, False)
            literal = model.clipped(n, m)
            require(all(x <= y for x, y in zip(literal, a, strict=True)), "clipped loss")
            regret = max(x-y for x, y in zip(literal, b, strict=True))
            require(regret >= prices["anchored"], "oracle breach")
            counts["clipped"][regret] += 1
        for fixed, name in enumerate(CASES[:2]):
            require(max(counts[name]) == model.ceiling(n, fixed), "wrong width guarantee")
    return dict(states=offset//4, intervals_sha256=digest(check), regret=counts,
                free_two=special, layouts={k: p.audit() for k, p in pools.items()})


if __name__ == "__main__":
    print(json.dumps(audit(independent()), sort_keys=True, indent=2))
