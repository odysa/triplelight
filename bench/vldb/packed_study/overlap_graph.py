"""Fixed lexical graph, prospective same-order assignments and independent ID oracle."""
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, product
import json

from role_checks import require
from role_layout import Prefix, frame, verify
from role_payload_plan import DIRECTORY
from role_release import digest


ARMS = ("cursor", "off", "empty", "mask", "source", "all", "words")
CACHES = (11, 64)
FLAGS = dict(TL_PACKED_TAIL="stream", TL_PACKED_LAYOUT="adaptive", TL_PACKED_SOURCE="all",
             TL_PACKED_FILTER="fence", TL_PACKED_MULTI="window", TL_PACKED_GUARD="owners",
             TL_PACKED_TARGET_LIMIT="span", TL_PACKED_SCRATCH="single",
             TL_PACKED_BOUNDARY="edges", TL_PACKED_TRACE="1", TL_PACKED_BORROW="0",
             TRIPLELIGHT_TRACE_BLOCK_CACHE="1", RAYON_NUM_THREADS="1")
DRIVERS = dict(
    floor=range(31), left=range(65504, 65536), touch=range(65505, 65537),
    seam=range(65504, 65569), dense=range(64512, 66560), near=range(0, 65537, 64),
    stride=range(0, 131072, 64), shifted=range(1, 131072, 64), narrow=range(53000, 61000, 6),
    outliers=(0, *range(65024, 66047), 131071), tail=range(130047, 131072),
)
TARGETS = dict(
    all=range(131072), upper=range(65536, 131072), lower=range(65536),
    middle=range(49152, 81921), even=range(0, 131072, 2),
)
DOMAINS = {**DRIVERS, **TARGETS}
CASES = (
    ("floor", "all"), ("left", "upper"), ("touch", "upper"),
    ("seam", "lower", "upper"), ("dense", "all"), ("dense", "upper"),
    ("stride", "middle"), ("stride", "middle", "upper"), ("near", "upper"),
    ("shifted", "even"), ("outliers", "middle"), ("narrow", "all"),
)


def nt(*, domains=DOMAINS):
    return "".join(f"<urn:k{i:06}> <urn:{key}> <urn:tag> .\n"
                   for key, values in domains.items() for i in values).encode()


def transfer():
    def key(names):
        return sha256(("overlap.v1/" + "/".join(names)).encode()).digest()
    for count in (1, 2):
        rows = []
        for base, rest in product(DRIVERS, combinations(TARGETS, count)):
            targets = sorted(rest, key=lambda k: (len(TARGETS[k]), k))
            query = (base, *targets)
            if base != "floor" and query not in CASES:
                rows.append(query)
        yield from sorted(rows, key=key)[:6]


def oracle(names, *, domains=DOMAINS):
    # The external dictionary assigns sorted IDs to all IRIs. No predicate
    # sorts between two numbered subjects. Every subject occurs under all.
    terms = sorted((*domains, "tag"))
    require(not any(k.startswith("k") for k in terms), "overlapping lexical keys")
    base = (1 << 60) + sum(k < "k" for k in terms)
    ids = [i for i in domains[names[0]] if all(i in domains[t] for t in names[1:])]
    result = sha256(b"".join((base + i).to_bytes(8, "little") for i in ids)).hexdigest()
    return dict(names=list(names), count=len(ids), digest=result)


class Layout:
    """All physical ranks and encoded lengths reconstructed from the generator."""
    def __init__(self, snapshot=None, *, domains=DOMAINS):
        terms = sorted((*domains, "tag"))
        base = (1 << 60) + sum(k < "k" for k in terms)
        code = {k: (1 << 60) + i + 131072 * (k > "k") for i, k in enumerate(terms)}
        count = sum(map(len, domains.values()))
        self.lists = {}
        rows = []
        for name in sorted(domains):
            ids = tuple(i + base for i in domains[name])
            start = len(rows)
            rows.extend((code[name], code["tag"], value) for value in ids)
            self.lists[name] = Prefix("pos", start, len(rows), ids, count)
        if snapshot is not None:
            self.sizes = verify(rows, snapshot["files"]["pos"])
        else:
            self.sizes = [len(frame(rows[i:i + 256])) for i in range(0, len(rows), 256)]

    def bytes(self, ranks):
        return sum(self.sizes[i] for _, i in ranks)


@lru_cache(maxsize=1)
def registration():
    from overlap_price import predict
    graph = nt()
    names = list(CASES) + list(transfer())
    require(len(set(names)) == 24, "duplicate case")
    schedule = list(product(range(24), CACHES, ARMS))
    layout = Layout()
    forecasts = [predict(layout, names[i], cache, arm) for i, cache, arm in schedule]
    return dict(graph=sha256(graph).hexdigest(), triples=graph.count(b"\n"), options=FLAGS,
                queries=list(map(oracle, names)), assignments=[list(row) for row in schedule],
                directory=DIRECTORY, forecasts=digest(forecasts))


if __name__ == "__main__":
    print(json.dumps(registration(), indent=2, sort_keys=True))
