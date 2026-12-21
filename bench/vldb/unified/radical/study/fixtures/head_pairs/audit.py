"""Check repeated inputs, exact distance cells, multiplicity and witness charges."""

from hashlib import sha256
from pathlib import Path
import struct


PANELS = {
    "pilot-compact": (
        "16715ad538bc4eb29eeffb3373fc9146d1801c5f441c1ddf280464f176a89380",
        "9bfb8664b6aa9f2702221a666afc292264a2ae8b4affecbef32c4da913520a4a",
    ),
    "pilot-expanded": (
        "4282041365cd7aa9dab378f66ec1f6e9712346ae47cb741abfdacb648ec091ac",
        "b50bcf26fe2ad5fea66ca969d2af79edb5c80d0fac732ca41736ca528c4449ec",
    ),
    "pilot-ontology": (
        "14de55904eca82e8a19ae33e36ebccad2ed065ad2cd2486c8a8ee0a61699b5b2",
        "5235322952575595a1b9032123370d67cfb4345b36fec66c3e4303738c6b3af8",
    ),
    "pilot-citations": (
        "b6f7c27db363f9d190d9a806a1bc421b60b206ca18c9f036b4ee601786014e4a",
        "b782bb5cf4be728ce9989daf098811acc0400f6bbadc4927310253ae3e4268be",
    ),
    "10m-adaptive": (
        "6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d",
        "559821744e513a30d2852506f5596cdacd106170e7d97eb6250ea98f0889b8c8",
    ),
}
BIG = "a81c1a01f0750dabdf7e58e7d24bcfbf30913609897626b914995ef6b577287c"
SCHEDULES = ("forward", "reverse", "paired")
LIMIT = 256 << 20
RSS = 2 << 30
RESERVE = 15 << 30


def digest(path):
    h = sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fields(output):
    """The wire reader returns only integer counters and integer arrays."""
    result = {}
    for line in output.splitlines():
        key, *items = line.split()
        if key in ("source", "target", "rectangle", "path"):
            result.setdefault(key, []).append(list(map(int, items)))
            continue
        pairs = [word.split("=") for word in items]
        row = {label: int(value) for label, value in pairs}
        if key in result or len(row) != len(items) or any(v < 0 for v in row.values()):
            raise ValueError("repeated field or invalid counter")
        result[key] = row
    return result


def cells(packet):
    left, right = (packet[axis] for axis in ("left", "right"))
    if (
        packet["schema"] != "ordered-positive-17-v1"
        or packet["outer"] != "left"
        or len(left) != 17
        or len(right) != 17
        or sorted(left) != left
        or sorted(right) != right
    ):
        raise ValueError("invalid packet")
    positive = {}
    total = 0
    for i, row in zip(range(17), packet["distance"], strict=True):
        for j, distance in zip(range(17), row, strict=True):
            if distance > 0:
                positive[i, j] = distance
                total += left[i][1] * right[j][1]
            elif distance < 0:
                raise ValueError("negative distance")
    if packet["pairs"] != len(positive) or packet["positive"] != total:
        raise ValueError("wrong weighted total")
    return positive


def rectangles(r, oracle):
    blocks = r.get("rectangle", [])
    if len(blocks) != r["result"]["rectangles"] or blocks != sorted(blocks):
        raise ValueError("unordered or missing rectangles")
    assignment = {}
    seen = [set(), set()]
    swaps = 0
    for index, (i0, i1, j0, j1, a, b) in enumerate(blocks):
        if not (0 <= i0 < i1 <= 17 and 0 <= j0 < j1 <= 17 and min(a, b) >= 0):
            raise ValueError("malformed rectangle")
        seen[0].add((i0, i1))
        seen[1].add((j0, j1))
        for i in range(i0, i1):
            for j in range(j0, j1):
                if (i, j) in assignment or a + b + 1 != oracle.get((i, j)):
                    raise ValueError("wrong length or overlapping rectangle")
                assignment[i, j] = index
                swaps += a // 2
    for domain, name in zip(seen, ("left", "right")):
        ends = sorted(domain)
        if len(ends) > r[name]["classes"] or any(
            u[1] > v[0] for u, v in zip(ends, ends[1:])
        ):
            raise ValueError("inconsistent block classes")
    if assignment.keys() != oracle.keys():
        raise ValueError("missing rectangle")
    return assignment, swaps


def witnesses(packet, r, oracle):
    if packet["left"] != r["source"] or packet["right"] != r["target"]:
        raise ValueError("changed endpoint order")
    owner, swaps = rectangles(r, oracle)
    shared = {}
    edges = set()
    ids = 0
    longest = 0
    for (a, b), row in zip(oracle, r.get("path", []), strict=True):
        i, j, *path = row
        if (
            (a, b) != (i, j)
            or len(path) != oracle[i, j] + 1
            or path[0] != packet["left"][i][0]
            or path[-1] != packet["right"][j][0]
            or path[1:-1] != shared.setdefault(owner[i, j], path[1:-1])
        ):
            raise ValueError("incorrect chain, order or interior")
        ids += len(path)
        longest = max(longest, len(path))
        edges.update((s, packet["predicate"], o) for s, o in zip(path, path[1:]))
    bill = r["proof"]
    if (
        bill["ids"] != ids
        or bill["steps"] != ids - 2 * len(oracle)
        or bill["swaps"] != swaps
        or bill["buffer"] < 8 * longest
        or bill["vectors"] > r["result"]["reserved"]
    ):
        raise ValueError("missing output charge")
    return edges


def search(packet, r, policy, cap=LIMIT):
    state, work, request = r["open"], r["work"], r["result"]
    if (
        state["image"]
        != sum(state[k] for k in ("payload", "framing", "navigation", "replicas"))
        or min(r["checks"]["decode"], r["checks"]["validate"]) < 0
    ):
        raise ValueError("incorrect image charges")
    probes = request["predicate"]
    classes = 1
    arrivals = 0
    for side, other in (("left", "reverse"), ("right", "forward")):
        v = r[side]
        n = len(set(term for term, _ in packet[side]))
        if (
            n != v["distinct"]
            or not 0 < v["classes"] <= n
            or not v["classes"] <= v["seeded"] <= v["reached"]
            or v["reached"] > v["classes"] * state["heads"]
            or v["expanded"] > v["reached"]
            or v["transitions"] < v["reached"] - v["seeded"]
        ):
            raise ValueError("inconsistent endpoint compression or execution")
        if policy == other and any(
            v[k] for k in ("expanded", "probes", "transitions", "jumps", "expansion")
        ):
            raise ValueError("inactive direction performed work")
        probes += v["signatures"] + v["expansion"]
        classes *= v["classes"]
        arrivals += v["reached"] - v["seeded"]
    if (
        work["decoded"]
        or work["reads"] != probes
        or work["sorted"] < 34
        or request["total"] != packet["positive"]
        or request["rectangles"] > min(classes, packet["pairs"])
        or request["reused"] > classes
        or request["improved"] > request["rectangles"]
        or request["reserved"] > cap
        or request["fresh"] != arrivals
        or request["prior"] < classes
    ):
        raise ValueError("missing query work or wrong answer")
    if "cache" in r:
        t = r["cache"]
        if (
            t["lines"] != (state["image"] + 63) // 64
            or not probes <= 8 * t["refs"] <= 2 * probes
            or max(t["small"], t["large"]) > t["refs"]
            or any(k in r for k in ("path", "rectangle", "proof", "source", "target"))
        ):
            raise ValueError("wrong trace or materialized scalar")


def compare(packet, policy, scalar, product):
    truth = cells(packet)
    search(packet, scalar, policy)
    search(packet, product, policy)
    for k in ("open", "checks", "left", "right"):
        if scalar[k] != product[k]:
            raise ValueError(f"inconsistent {k}")
    for section, optional in (("work", "buffered"), ("result", "reserved")):
        a, b = scalar[section], product[section]
        if a[optional] > b[optional] or {**a, optional: b[optional]} != b:
            raise ValueError("different scalar and product search")
    if "cache" not in scalar or "cache" in product:
        raise ValueError("unexpected cache model activation")
    return witnesses(packet, product, truth)


def validate_rows(path, packet, edges):
    missing = set(edges)
    count = 0
    prior = None
    selected = 0
    with path.open("rb") as source:
        for block in iter(lambda: source.read(24 * 65536), b""):
            for triple in struct.iter_unpack("<QQQ", block):
                if prior is not None and prior >= triple:
                    raise ValueError("expected strict SPO")
                prior = triple
                count += 1
                if triple[1] == packet["predicate"]:
                    selected += 1
                    missing.discard(triple)
    if missing or count != packet["rows"] or selected != packet["predicate_edges"]:
        raise ValueError("missing edge or wrong source")


def edge_digest(edges):
    h = sha256()
    for edge in sorted(edges):
        h.update(struct.pack("<QQQ", *edge))
    return h.hexdigest()
