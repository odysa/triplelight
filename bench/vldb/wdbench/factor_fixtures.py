"""Deterministic support and skew cases with counts derived from their construction."""

from dataclasses import dataclass

from factor_scope import mirror

SIZE = 1024


@dataclass(frozen=True)
class Fixture:
    name: str
    body: str
    count: int
    auto_exceptions: int

    def query(self):
        return mirror(f"SELECT * WHERE {{ {self.body} }}".encode())


def graph(size=SIZE):
    """Rows denote an RDF set. Leaf IRIs deliberately recur in unrelated roles."""
    def fact(s, p, o):
        return f"<urn:mass:{s}> <urn:mass:{p}> <urn:mass:{o}> .\n".encode()

    for i in range(size):
        key = f"k{i}"
        yield fact(key, "role", "base")
        for j in range(2):
            yield fact(key, "dense", f"v{j}")
            yield fact(f"out{i}", "away", f"v{j}")
        if i < 32:
            for j in range(4 if i < 16 else 1):
                yield fact(key, "sparse", f"v{j}")
        if i < 16:
            for j in range(3 if i < 8 else 1):
                yield fact(f"v{j}", "back", key)
        else:
            yield fact(key, "gate", "in")
    for j in range(size * 4):
        yield fact("k0", "spike", f"v{j}")


def fixtures(size=SIZE):
    anchor = "?x1 <urn:mass:role> <urn:mass:base>"
    second = anchor.replace("?x1", "?x5")
    single = "OPTIONAL { ?x1 <urn:mass:sparse> ?x2 }"
    inv = "OPTIONAL { ?x3 <urn:mass:back> ?x1 }"
    failed = "OPTIONAL { ?x1 <urn:mass:gate> <urn:mass:in> . ?x1 <urn:mass:sparse> ?x2 }"
    yield Fixture("sparse", f"{anchor} {single}", size + 16 * 3, 1)
    yield Fixture("inverse", f"{anchor} {inv}", size + 8 * 2, 1)
    yield Fixture("dense", anchor + " OPTIONAL { ?x1 <urn:mass:dense> ?x2 }", size * 2, 0)
    yield Fixture("outside", anchor + " OPTIONAL { ?x1 <urn:mass:away> ?x2 }", size, 0)
    yield Fixture("spike", anchor + " OPTIONAL { ?x1 <urn:mass:spike> ?x2 }", size * 5 - 1, 0)
    yield Fixture("shared_domain", f"{anchor} {single} {inv}", size - 16 + 8 * 12 + 8 * 4, 1)
    yield Fixture("repeat", f"{anchor} {single} " + single.replace("?x2", "?x4"), size + 16 * 15, 1)
    yield Fixture("failed_owner", f"{anchor} {failed} {inv}", size + 8 * 2, 1)
    yield Fixture("binary_base", f"?x1 <urn:mass:dense> ?x4 {single}", 2 * (size + 16 * 3), 1)
    yield Fixture("joined_base", f"{anchor} . ?x1 <urn:mass:dense> ?x4 {single}", 2 * (size + 16 * 3), 0)
    yield Fixture("product", f"{anchor} . ?x1 <urn:mass:dense> ?x4 . {second}", 2 * size * size, 0)
    yield Fixture("optional_product", f"{anchor} . {second} {single}", (size + 16 * 3) * size, 1)
