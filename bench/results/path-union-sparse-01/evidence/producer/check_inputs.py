"""Regenerate the planned matrix and check the rank transition by topological longest paths."""

from io import BytesIO
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import digest, iri, prepare, require, wire
from protocol import calls, schedule
import adversary

MATRIX = (
    ("small", 1, 0, 0, 64, 1),
    ("expanded", 8, 0, 0, 64, 1),
    ("control32", 1, 32768, 0, 64, 0),
    ("pressure32", 1, 32768, 0, 1, 0),
    ("control40", 1, 40960, 0, 64, 0),
    ("pressure40", 1, 40960, 0, 1, 0),
    ("boundary64", 1, 0, 256, 64, 0),
    ("boundary2", 1, 0, 256, 2, 0),
    ("boundary1", 1, 0, 256, 1, 0),
    ("guard1", 1, 0, 8194, 1, 0),
)


def shape(graph, layout, width):
    # The generated N-Triples alphabet contains no spaces inside terms.
    # Sorted subjects form a topological order after removing the isolated self-loop.
    labels = {iri(p).encode() for p in ("pressure0", "pressure1", layout, "tail" + width)}
    seen = set()
    longest = {}
    loops = []
    previous = b""
    pairs = 0
    for line in BytesIO(graph):
        require(previous < line, "order or duplicate triple")
        previous = line
        u, p, v, dot = line.split()
        if p not in labels:
            continue
        pairs += 1
        require(dot == b"." and u <= v, "rank monotonicity")
        if u == v:
            loops.append(u)
        else:
            seen.add(u)
            longest[v] = max(longest.get(v, 0), longest.get(u, 0) + 1)
    last = iri("z-rank-0").encode()
    require(loops == [last] and last > max(max(seen), max(longest)), "isolated last rank")
    return len(seen & longest.keys()) + 1, max(longest.values()) - 1, pairs


def verify_shape(graph, depth):
    sizes = set()
    for layout, target in (("flat", 2), ("deep", depth)):
        for width, n in (("16", 65535), ("32", 65536)):
            found, d, pairs = shape(graph, layout, width)
            require((found, d) == (n, target), "domain size or depth")
            sizes.add(pairs)
    require(len(sizes) == 1 and 16 * min(sizes) > (1 << 20), "equal raw counts and stock first-step guard")


def fixture(scale, pressure, depth, cycles):
    if scale == 0:
        graph, cases = adversary.prepare()
        adversary.verify(graph)
    else:
        graph, cases = prepare(scale, pressure, depth)
    if depth:
        verify_shape(graph, depth)
    jobs = schedule(cases, cycles)
    total = sum(1 for job in jobs for _ in calls(job))
    if not scale:
        print("Challenge graph SHA-256", digest(graph), file=sys.stderr)
    return graph.count(b"\n"), len(cases), total, digest(graph) if scale else "registration", digest(wire(cases))


def matrix(challenge=False):
    records = [
        "name\tscale\tpressure\tboundary_depth\tmemory_mib\tcycles\ttriples\tcases\tassigned\tgraph_sha256\tcases_sha256"
    ]
    cache = {}
    profiles = (("adversary", 0, 0, 0, 1, 0),) if challenge else MATRIX
    for row in profiles:
        _, scale, pressure, depth, _, cycles = row
        key = scale, pressure, depth, cycles
        if key not in cache:
            cache[key] = fixture(*key)
        records.append("\t".join(map(str, row + cache[key])))
    return "\n".join(records) + "\n"


if __name__ == "__main__":
    for name, challenge in (("profiles.tsv", False), ("adversary.tsv", True)):
        data = matrix(challenge)
        require(data == Path(__file__).with_name(name).read_text(), "fixture drift")
        print(data, end="")
