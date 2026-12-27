"""Registered A119 assignments and validation of aggregate request coverage."""

from itertools import product
from common import check, uint

GRAPHS = ("compact", "expanded")
ARMS = ("A117", "A118", "Auto")
ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")
ROW_COUNT = {"compact": 299694, "expanded": 1001790}
CALLS = {"compact": 272268, "expanded": 272330}
SCANS = {"compact": 1176, "expanded": 1418}
REQUESTS = {"compact": 6614, "expanded": 6622}
IMAGE = {
    "compact": ((788992, 821376), (813982, 815106)),
    "expanded": ((2461432, 2494724), (2435040, 2435944)),
}
COMMON = "label status timeout involuntary voluntary major minor user_ns system_ns wall_ns rss".split()
META = {
    "truth": "bytes allocated",
    "query": (
        "rows serialized core retained scenario_bytes read_ns open_ns stage_ns scratch_ns "
        "scratch_bytes query_bytes truth_bytes plan_bytes requests groups_total_ns "
        "groups_paid_ns setup_ns"
    ),
    "build": "rows serialized input read_ns decode_ns encode_ns write_sync_ns ingest_ns",
}


def schedule():
    for phase in ("query", "build"):
        for b, triplet in enumerate(("ABC", "BCA", "CAB", "CBA", "ACB", "BAC")):
            for graph in GRAPHS[:: 1 if b % 2 == 0 else -1]:
                for seat, code in enumerate(triplet):
                    arm = ARMS[ord(code) - ord("A")]
                    yield f"{phase}.{b}.{graph}.{seat}.{arm}", phase, b, graph, arm


def groups(key):
    """Overlapping diagnostics. Only primary_grouped sums disjoint primary cells."""
    yield "cell/" + key
    if key in ("first", "extras", "mixed", "pressure_warm"):
        yield key
        return
    kind, o, prefix, right = key.split("/")
    if kind.startswith("pressure_"):
        _, family, result, side = kind.split("_")
        yield "pressure"
        for k in (family, result, side, o, f"{o}/{family}/{result}"):
            yield "pressure/" + k
        return
    if kind == "shape":
        yield "join_shape/" + right
        yield f"join_shape/{o}/{right}"
        return
    op = kind
    for family, types in (
        ("seek", ("actual", "edge")),
        ("probe", ("hit", "miss")),
        ("roof", ("joint", "local", "overlap", "after")),
    ):
        if kind in types:
            op = family
            yield f"{op}/tier/{kind}"
            yield f"{op}/axis/{o[0]}/{kind}"
    yield op
    yield f"{op}/order/{o}"
    yield f"{op}/axis/{o[0]}"
    yield f"{op}/prefix/{prefix}"
    if op == "seek":
        yield f"seek/{o[0]}/{prefix}"
        yield f"seek/{o[0]}/{prefix}/{kind}"
        yield f"seek/{o}/{prefix}"
    if op == "join":
        yield "join/matching_axis" if o[-1] == right[-1] else "join/cross_axis"
        yield "join/free/" + o[-1]
    if op in ("count", "seek", "range", "join"):
        yield "primary_grouped"
        yield "primary_order/" + o


def plan(graph, coverage):
    expanded = graph == "expanded"
    size = 115 + int(expanded)
    cells = {}
    support = set()

    def observe(key, n, positive=None):
        support.add(key)
        data = coverage[key]
        check(len(data) == (5 if key.startswith("pressure") else 3) and all(map(uint, data)), "coverage")
        count, hit, rows = data[:3]
        check(count == n and hit <= count and rows >= hit and bool(hit) == bool(rows), "coverage count")
        if positive is not None:
            check(hit == positive, "registered polarity")
        return data

    for order in ORDERS:
        for prefix in range(3):
            suffix = f"/{order}/{prefix}/-"
            cells["count" + suffix] = (40, (128, 16, 16)[prefix], 0)
            cells["actual" + suffix] = (80, (96, 24, 12)[prefix], 0)
            cells["edge" + suffix] = (80, 64, 0)
            n = 1 if prefix == 0 else 4
            key = "scan" + suffix
            emitted = observe(key, n, n)[2]
            check(n <= emitted <= 64 * n, "scan bound")
            cells[key] = (n, 8 if prefix == 0 else 4, emitted)
        cells[f"range/{order}/2/-"] = (160, 8, 0)
        for tag in ("hit", "miss"):
            key = f"{tag}/{order}/3/-"
            n = 40 if tag == "hit" else 0
            check(observe(key, 40, n)[2] == n, "exact probe")
            cells[key] = (40, 16, 0)
        for rhs in ORDERS:
            key = f"join/{order}/2/{rhs}"
            observe(key, 16)
            cells[key] = (16, 16, 0)
        if order[0] != "p":
            joint, local = (110, size - 112) if order[0] == "o" else (12, 2)
            for label, n in (
                ("joint", joint),
                ("local", local),
                ("overlap", size - joint - local),
                ("after", size),
            ):
                cells[f"{label}/{order}/0/-"] = (n, -(-1024 // n), 0)
    check(sum(v[2] for v in cells.values()) == SCANS[graph], "scan row census")
    positives = 0
    for axis in "spo":
        same = 8 if expanded else 24
        kinds = {"identity": 16, "mixed": 128}
        kinds.update({"free_p": 48} if axis == "p" else {"same_p": same, "other_p": 48 - same})
        for kind, n in kinds.items():
            key = f"shape/{axis}/2/{kind}"
            positive = n if kind == "identity" else (8 if expanded else 24) if kind == "free_p" else 0
            observe(key, n, positive)
            cells[key] = (n, 16, 0)
            positives += positive
        keys = [k for k in support if k.startswith("join/") and k.split("/")[1][-1] == axis]
        shapes = [k for k in support if k.startswith("shape/" + axis + "/")]
        for j in range(3):
            check(sum(coverage[k][j] for k in keys) == sum(coverage[k][j] for k in shapes), "shape overlap")
    check(positives == (56 if expanded else 72), "primary join positives")
    for order, kind, result in product(("pso", "pos"), ("same", "cross", "skew"), ("hit", "zero")):
        f, r = [f"pressure_{kind}_{result}_{d}/{order}/2/{order}" for d in "fr"]
        for key in (f, r):
            observe(key, 1, int(result == "hit"))
            cells[key] = (1, 16, 0)
        _, _, answer, left, right = coverage[f]
        check(0 < left <= right <= 32768 and answer <= left, "pressure degree")
        check(kind == "same" or ((kind == "skew") == (right > 8 * left)), "pressure skew")
        check(coverage[r] == coverage[f][:3] + [right, left], "pressure reversal")
    check(support == set(coverage) and len(cells) == 177, "cell universe")
    return cells


def sequence(graph, cells, block):
    def rotated(names):
        k = block * len(names) // 6
        return names[k:] + names[:k]

    regular = sorted(k for k in cells if not k.startswith("pressure_"))
    pressure = sorted(k for k in cells if k.startswith("pressure_"))
    yield "first", (5136, 1, 0)
    yield "extras", (REQUESTS[graph] - 5136 - 24, 1, SCANS[graph])
    yield "mixed", (5136, 4, 0)
    for k in rotated(regular):
        yield k, cells[k]
    yield "pressure_warm", (24, 1, 0)
    for k in rotated(pressure):
        yield k, cells[k]


def validate_process(p, label, phase, graph, arm=None, paid=None, scenario_bytes=None):
    meta = META[phase].split()
    fields = set(COMMON + meta)
    if phase == "build":
        fields.update(("bytes", "allocated"))
    check(set(p) == fields and p["label"] == label, "process roster")
    check(p["timeout"] is False and p["status"] == 0, "process failure")
    check(all(uint(p[k]) for k in fields - {"label", "timeout"}), "process field")
    check(
        0 < p["wall_ns"] <= 60_000_000_000 and p["user_ns"] + p["system_ns"] > 0 and p["rss"] > 0,
        "process resource",
    )
    if phase == "truth":
        check(p["bytes"] > 0, "prepared scenario")
        return
    wire, retained = IMAGE[graph][int(arm == "Auto")]
    check(
        all(p[k] > 0 for k in meta) and p["rows"] == ROW_COUNT[graph] and p["serialized"] == wire,
        "image or process size",
    )
    if phase == "build":
        ns = sum(p[k + "_ns"] for k in ("read", "decode", "encode", "write_sync"))
        check(
            p["bytes"] == wire and p["input"] == 24 * p["rows"] and ns == p["ingest_ns"] <= p["wall_ns"],
            "reconstruction stages",
        )
    else:
        ns = sum(p[k + "_ns"] for k in ("read", "open", "stage", "scratch"))
        check(
            ns == p["setup_ns"]
            and ns + p["groups_total_ns"] <= p["wall_ns"]
            and paid == p["groups_paid_ns"] <= p["groups_total_ns"],
            "reader stages",
        )
        check(
            p["requests"] == REQUESTS[graph]
            and p["retained"] == retained
            and p["core"] == wire - 52
            and p["scenario_bytes"] == scenario_bytes,
            "reader bytes",
        )
