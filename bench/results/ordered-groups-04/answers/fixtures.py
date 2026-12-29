"""Declare the synthetic contrasts and derive one versioned dependency graph offline."""

import hashlib
import re
import tomllib
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCK_SHA = "a458d6b3515f7a5609b2824b2881637392b36939f8796003b29a35b3e7d83c5c"
PROJECTION_SHA = "1a2508a5292060c204d801559b1ddbd75d80d5eb00ad006213f684f484326471"
ORDER = {
    "grouped": "?name DESC(?y) ?suffix",
    "blocked": "?name DESC(?y) ?x ?suffix",
    "resolved": "?name ?x DESC(?y) ?suffix",
}
PROFILES = ("front", "late", "swap", "burst", "cargo")
SPELLING = dict(front="t", late="i", swap="r", burst="s", cargo="t")


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class Request:
    name: str
    profile: str
    mask: str
    ordering: str
    text: str

    @property
    def category(self):
        return self.mask if self.ordering == "grouped" else self.ordering


def namespace(profile):
    return "urn:cp:" + "abcde"[PROFILES.index(profile)] + ":"


def requests():
    for profile in PROFILES:
        cargo = profile == "cargo"
        ns = namespace(profile)
        spelling = SPELLING[profile]
        for ordering, order in ORDER.items():
            for bit in (1,) if cargo else (0, 1):
                name = f"{profile}{bit}{ordering[0]}"
                p = f"<{ns}p{bit}>"
                path = {"t": f"?x {p}+ ?y", "i": f"?y ^{p}+ ?x", "r": f"?x ^{p}+ ?y", "s": f"?y {p}+ ?x"}[
                    spelling
                ]
                witness = f"?w {p} ?x" if cargo else f"?x <{ns}evidence> ?w"
                atoms = (
                    f"?k <{ns}kind> <{ns}scope>",
                    f"?k <{ns}left> ?x",
                    f"?x <{ns}family> ?name",
                    f"?x <{ns}origin> ?suffix",
                    witness,
                    f"?k <{ns}right> ?y",
                    path,
                )
                text = "SELECT ?y ?name ?suffix WHERE { " + " . ".join(atoms) + " . } ORDER BY " + order
                yield Request(name, profile, "mixed" if bit else "equal", ordering, text)


def synthetic(profile, scale):
    """One shared outside relation and two degree-preserving variants of a directed relation."""
    ns = namespace(profile)
    small = scale == "small"
    transposed = profile in ("swap", "burst")
    skew = profile in ("late", "burst")
    prefixes = 4 if small else 32
    width = 4 if transposed else 2
    nx = width * prefixes
    ny = prefixes * (2 if transposed else 4)
    degree = ny // (4 if small else 8)
    if small:
        multiplicities = (1,) * width
    elif skew:
        multiplicities = (1, 19) if width == 2 else (1, 3, 7, 29)
    else:
        multiplicities = (10,) * width
    # Endpoint ranks and input order are separate from the comparison keys.
    sx, sy = {"front": (1, 1), "late": (-1, 5), "swap": (3, -1), "burst": (13, 7)}[profile]
    xs = [f"{ns}x{(i * sx + (3 if skew else 0)) % nx:03d}" for i in range(nx)]
    ys = [f"{ns}y{(i * sy + (7 if transposed else 0)) % ny:03d}" for i in range(ny)]
    need(len(set(xs)) == nx and len(set(ys)) == ny, "noninvertible permutation")
    yield ns + "k", ns + "kind", ns + "scope"
    for y in ys:
        yield ns + "k", ns + "right", y
    groups = []
    cursor = 0
    for group in range(prefixes):
        amount = degree
        if skew:
            amount += (1 if group % 2 else -1) * (degree // 2)
        targets = {ys[i % ny] for i in range(cursor, cursor + amount)}
        groups.append(targets)
        cursor += amount
        for slot, mult in enumerate(multiplicities):
            i = group * width + slot
            x = xs[i]
            yield ns + "k", ns + "left", x
            yield x, ns + "family", f"{ns}f{group:03d}"
            yield x, ns + "origin", f"{ns}o{prefixes - group - 1:03d}"
            for w in range(mult):
                yield x, ns + "evidence", f"{ns}w{i:03d}{w:03d}"
    equal = [groups[i // width] for i in range(nx)]
    mixed = [targets.copy() for targets in equal]
    # Each x keeps its outdegree, each y its indegree and its evidence-weighted indegree.
    swaps = {
        "front": [0],
        "late": [prefixes - 2],
        "swap": range(0, prefixes, 4),
        "burst": range(0, prefixes, 2),
    }[profile]
    for first in swaps:
        i = first * width + width - 1
        j = i + width
        a, b = mixed[i], mixed[j]
        need(not a & b, "switch requires disjoint endpoints")
        amount = min(len(a), len(b)) if profile == "burst" else 1
        move_a, move_b = set(sorted(a)[:amount]), set(sorted(b)[-amount:])
        mixed[i] = (a - move_a) | move_b
        mixed[j] = (b - move_b) | move_a
    for bit, relation in enumerate((equal, mixed)):
        for x, targets in zip(xs, relation, strict=True):
            for y in sorted(targets):
                a, b = (y, x) if SPELLING[profile] in ("r", "s") else (x, y)
                yield a, ns + f"p{bit}", b


def project_lock(lock):
    """Resolve package IDs only within the pinned Cargo metadata."""
    raw = lock.read_bytes()
    need(sha(raw) == LOCK_SHA, "Cargo.lock byte commitment changed")
    records = tomllib.loads(raw.decode("utf-8"))["package"]
    by_name = defaultdict(list)
    for i, rec in enumerate(records):
        by_name[rec["name"]].append(i)
    lines = ["index\tname\tversion\torigin\tsuppliers"]
    for i, rec in enumerate(records):
        links = set()
        for dep in rec.get("dependencies", []):
            parts = dep.split()
            need(1 <= len(parts) <= 2, "unknown dependency form")
            hits = [j for j in by_name[parts[0]] if len(parts) == 1 or records[j]["version"] == parts[1]]
            need(len(hits) == 1, "ambiguous or missing dependency")
            links.add(hits[0])
        origin = "registry" if "source" in rec else "local"
        lines.append(
            "\t".join((str(i), rec["name"], rec["version"], origin, ",".join(map(str, sorted(links))) or "-"))
        )
    return ("\n".join(lines) + "\n").encode("ascii")


def cargo(lock):
    """Recheck the original lock when supplied. The frozen projection works offline."""
    raw = (ROOT / "cargo.tsv").read_bytes()
    need(sha(raw) == PROJECTION_SHA, "Cargo projection changed")
    if lock is not None:
        need(project_lock(lock) == raw, "projection differs from the original lock")
    records, edges = [], []
    for line in raw.decode("ascii").splitlines()[1:]:
        index, name, version, origin, suppliers = line.split("\t")
        i = len(records)
        need(i == int(index), "package numbering")
        records.append((name, origin, "urn:crate:" + name + "@" + version))
        if suppliers != "-":
            edges.extend((i, int(j)) for j in suppliers.split(","))
    need(len(records) == 129 and len(edges) == 234, "dependency metadata size")
    consumers = {i for i, _ in edges}
    suppliers = {j for _, j in edges}
    ns = namespace("cargo")
    yield ns + "k", ns + "kind", ns + "scope"
    for j in sorted(suppliers):
        yield ns + "k", ns + "right", records[j][2]
    for i in sorted(consumers & suppliers):
        name, origin, version = records[i]
        yield ns + "k", ns + "left", version
        yield version, ns + "family", "urn:package:" + name
        yield version, ns + "origin", "urn:source:" + origin
    for i, j in edges:
        yield records[i][2], ns + "p1", records[j][2]


def graph(scale, lock=None):
    need(scale in ("small", "large"), "scale")
    seen = set()
    lines = []
    for profile in PROFILES:
        terms = cargo(lock) if profile == "cargo" else synthetic(profile, scale)
        for triple in terms:
            need(triple not in seen, "duplicate RDF triple")
            need(all(re.fullmatch(r"urn:[\w@:.+\-]+", t) for t in triple), "unsupported IRI")
            seen.add(triple)
            lines.append("<{}> <{}> <{}> .\n".format(*triple))
    return "".join(lines).encode("ascii")
