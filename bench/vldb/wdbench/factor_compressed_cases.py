"""Four root policies and independently controlled OPTIONAL schedules over identical RDF graphs."""

from factor_fixtures import Fixture
from factor_race import FOLLOW, cases as previous, source_graph
from factor_scope import require

POLICIES = ("scalar", "cursor", "packed", "auto")
ORDERS = ("joined", "follow")
ARMS = tuple(f"{mode}/{policy}" for mode in ORDERS for policy in POLICIES)
STARTS = len(ARMS)
# Preserve the original eight-arm archive, including every rotation.
WITH_DIRECT = tuple(f"direct/{policy}" for policy in POLICIES) + ARMS
WITH_DEFER = WITH_DIRECT + tuple(f"defer/{policy}" for policy in POLICIES)


def graph(size):
    require(size % 32 == 0)
    yield from source_graph(size, FOLLOW)
    for key in range(size):
        for name, present in (("full", True), ("even", key % 2 == 0), ("rare", key < size // 32)):
            if present:
                yield f"<urn:source> <urn:{name}> <urn:mass:k{key}> .\n".encode()


def cases(size, arms=ARMS):
    for item in previous(size, FOLLOW):
        if item.name in ("joined_aligned", "joined_alias", "joined_guard", "alternating_join", "mixed_join"):
            yield item
    role = "?x1 <urn:mass:role> <urn:mass:base>"
    gate = "?x1 <urn:mass:gate> <urn:mass:in>"
    fixed = f"{role} . {gate}"
    dense = "OPTIONAL { ?x1 <urn:mass:dense> ?x2 }"
    repeated = dense.replace("?x2", "?x3")
    sparse = "?x1 <urn:mass:sparse> <urn:mass:v0>"
    even = "<urn:source> <urn:even> ?x1"
    triple = role + " . ?x1 <urn:mass:dense> <urn:mass:v0> . ?x1 <urn:mass:dense> <urn:mass:v1>"
    yield Fixture("duplicate_groups", f"{fixed} {dense} {repeated}", 4 * (size - 16), 0)
    yield Fixture("same_restriction", f"{role} . {role} {dense}", 2 * size, 0)
    yield Fixture("guarded", fixed + f" OPTIONAL {{ {sparse} . ?x1 <urn:mass:dense> ?x2 }}", size, 0)
    yield Fixture("tiny", f"{sparse} . {gate} {dense}", 32, 0)
    yield Fixture("empty", f"{role} . ?x1 <urn:mass:away> <urn:mass:v0> {dense}", 0, 0)
    yield Fixture("mixed_direction", f"{role} . {even} {dense}", size, 0)
    yield Fixture("three", triple + " OPTIONAL { ?x2 <urn:mass:back> ?x1 }", size + 16, 0)
    yield Fixture("uneven", f"{role} . <urn:source> <urn:rare> ?x1 {dense}", size // 16, 0)
    yield Fixture("incoming", f"<urn:source> <urn:full> ?x1 . {even} {dense}", size, 0)
    if arms == WITH_DEFER:
        one = "?x1 <urn:mass:spike> <urn:mass:v0>"
        rare = "OPTIONAL { ?x1 <urn:mass:sparse> ?x3 }"
        yield Fixture("one", f"{role} . {one} {dense} {rare}", 8, 0)
        two = "?x1 <urn:mass:dense> <urn:mass:v0>"
        alias = rare.replace("?x3", "?x4")
        yield Fixture("repeated_sparse", f"{role} . {two} {rare} {alias}", size + 16 * 15, 0)


def schedule(size, arms=ARMS):
    for rep in range(len(arms)):
        for index, item in enumerate(cases(size, arms)):
            shift = (rep + index) % len(arms)
            for route in arms[shift:] + arms[:shift]:
                first = (arms.index(route) + index + rep) % 2 == 0
                for traced in (first, not first):
                    yield dict(size=size, rep=rep, case=item.name, route=route, traced=traced), item
