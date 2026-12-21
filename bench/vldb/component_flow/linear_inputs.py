"""Frozen cyclic graphs, deliberately concentrated slot residues, and budget grid."""

from hashlib import sha256
from pathlib import Path

from .linear_model import ARMS, COLUMNS, DELIVERIES, fixtures
from .validate import prove

HERE = Path(__file__).parent
ARTIFACTS = HERE.parents[2] / "bench/results/runtime-accounting/flow"
QUERY = (
    b"SELECT ?x ?leaf ?z WHERE { ?x <urn:l> ?leaf . ?x <urn:f> <urn:A> . "
    b"<urn:B> <urn:h> ?x . <urn:s> <urn:g> ?z . ?x (<urn:p>/(<urn:q>)*) <urn:v0> }"
)
# Commitments for the four earlier unmodified depth controls, without
# requiring the sibling WDBench panel checkout for synthetic replay.
BASE = {
    16: "9f1f17104a1bdca4c23ac44cfb55f78af973764996bcbbb5fd8817ce79c836ff",
    17: "48ca4bd79e0374c1d7e323de2280f8c8b8597f3177a0337648b39d10c5a8edb1",
    4096: "40aa06c450e6ddbd992bd63316e1e2b3c70448e962696e0c844850736b4e4b2e",
    4097: "e47b411bdbb46999f60d9aed8221ee90dd76550e4da667538980759d088d46e7",
}
FIELDS = "frontier scratch work probes candidates relinks migrations peak admitted materialized".split()


def triples(case):
    # Preseed dense dictionary IDs independently of the path, all
    # predicates and all supports. The worker uses a serial loader.
    ids = case.ids()
    skew = case.layout in ("low", "high")
    if skew:
        for i in range(max(ids) + 1):
            name = f"u{i}"
            yield name, name, name

    def v(i):
        return f"u{ids[i - 1]}" if skew else f"v{i}"

    yield "v0", "q", "v0"
    for i in range(1, case.n + 1):
        yield v(i), "q", v(i - 1) if case.layout == "chain" else "v0"
    yield "v0", "q", v(case.n)
    for c, target, hit in [("c0000000", v(case.n), case.hit), ("d0", "away", True)]:
        yield c, "p", target
        if hit:
            yield c, "f", "A"
        yield "B", "h", c
        yield c, "l", "leaf"
    for j in range(4):
        yield "s", "g", f"z{j}"


def graph(case):
    return "".join(f"<urn:{s}> <urn:{p}> <urn:{o}> .\n" for s, p, o in triples(case)).encode()


def matrix():
    for i, case in enumerate(fixtures()):
        for policy, quota, vertices, work in case.settings():
            yield f"{i}\t{int(case.hit)}\t{policy}\t{quota}\t{vertices}\t{work}\n".encode()


def registration():
    cells = []
    prove(
        sha256(QUERY).hexdigest() == "54dc74a8c6fb011a614511e39f3fac999e01ed0c09902ef3dacf981724668ad2",
        "query differs",
    )
    for i, case in enumerate(fixtures()):
        data = graph(case)
        digest = sha256(data).hexdigest()
        if case.layout == "chain" and not case.hit:
            prove(digest == BASE[case.n + 1], "different historical control")
        cells.append(
            dict(
                ticket=i,
                **vars(case),
                rows=4 * case.hit,
                triples=data.count(b"\n"),
                bytes=len(data),
                sha256=digest,
            )
        )
    panel = b"".join(matrix())
    return dict(
        schema=1,
        sources={
            name: sha256((HERE / name).read_bytes()).hexdigest()
            for name in ("linear_inputs.py", "linear_model.py", "linear.py")
        },
        query_sha256=sha256(QUERY).hexdigest(),
        matrix_sha256=sha256(panel).hexdigest(),
        fixtures=cells,
        fields=FIELDS,
        arms=list(ARMS),
        deliveries=list(DELIVERIES),
        columns=COLUMNS,
        tickets=panel.count(b"\n") * len(ARMS) * len(DELIVERIES),
    )


def write_fixtures(directory, plan):
    (directory / "query.rq").write_bytes(QUERY)
    panel = b"".join(matrix())
    prove(sha256(panel).hexdigest() == plan["matrix_sha256"], "changed budget grid")
    (directory / "matrix.tsv").write_bytes(panel)
    for i, case in enumerate(fixtures()):
        data = graph(case)
        prove(sha256(data).hexdigest() == plan["fixtures"][i]["sha256"], "changed synthetic input")
        (directory / f"{i}.nt").write_bytes(data)
