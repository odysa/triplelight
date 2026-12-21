"""Check the exact anonymous multiplicity vectors for simple Cartesian-product mirrors."""

import argparse
from collections import Counter
from dataclasses import dataclass
import gzip
from math import prod
from pathlib import Path

from .output_limits import archived
from audit_pack import STORE, parse as unpack
import corpus_memory
from factor_diagnostic import encoded, write
from factor_scope import MANIFEST, digest, mirror, parse, pinned, require, variables

PROOFS = "28909332949acd243df87d696972f88c7241d0572dd4ea76fe05076357150aa9"


@dataclass(frozen=True)
class Product:
    key: str
    query: bytes
    factors: tuple[int, ...]
    tier: str

    @property
    def count(self):
        return prod(self.factors)

    @property
    def width(self):
        bits = self.count.bit_length()
        if bits <= 63:
            return "i64"
        if bits == 64:
            return "u64_only"
        if bits <= 128:
            return "u128_only"
        return "overflow"


def proof():
    raw = (archived.PACKS / "memory/proofs.json.gz").read_bytes()
    require(digest(raw) == PROOFS)
    checked = archived.read_probes()[2]
    unpacked = gzip.decompress(raw)
    require(digest(unpacked) == checked["source"])
    ledger = unpack(unpacked)
    require(ledger["source_manifest_sha256"] == MANIFEST and corpus_memory.wd.STORE == STORE)
    return ledger


def disjoint(query):
    atoms, branches = parse(query)
    names = [v for atom in atoms for v in variables(atom)]
    if branches or len(atoms) < 2 or len(names) > 126 or len(names) != len(set(names)):
        return None
    return len(atoms)


def resolve(cases, evidence):
    for case in cases:
        size = disjoint(case.query)
        if size is None:
            continue
        key = case.key
        forced = key in evidence["proofs"]
        require(forced != (key in evidence["controls"]))
        record = evidence["proofs"][key]["bounded"] if forced else evidence["controls"][key]
        factors = tuple(record["factors"])
        require(record["exact"] is True and len(factors) == size)
        require(all(type(n) is int and 0 <= n <= corpus_memory.TRIPLES for n in factors))
        yield Product(key, mirror(case.query), factors, "joint_refusal" if forced else "control")


def jobs(checkout):
    cases = [q for q in pinned(checkout) if q.category == "multiple_bgps"]
    subset = list(resolve(cases, proof()))
    require(len(cases) == 681 and len(subset) == len({p.key for p in subset}) == 227)
    return subset


def summary(subset):
    rows, widths, classifications = Counter(), Counter(), Counter()
    for p in subset:
        rows["eligible"] += 1
        rows["factors"] += len(p.factors)
        rows["over_cap"] += int(p.count > corpus_memory.CAP)
        rows["empty"] += int(not p.count)
        widths[p.width] += 1
        classifications[p.tier] += 1
    return dict(totals=rows, widths=widths, sources=classifications)


def scope(subset):
    records = [(digest(p.query), p.tier, p.factors) for p in subset]
    return dict(manifest=MANIFEST, store=STORE, memory=archived.MEMORY, proofs=PROOFS, cases=681, cap=corpus_memory.CAP,
                multiplicities=digest(encoded(records)), aggregate=summary(subset),
                atoms={str(n): summary([p for p in subset if len(p.factors) == n])
                       for n in sorted({len(p.factors) for p in subset})},
                bits=sorted(Counter(p.count.bit_length() for p in subset).items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, scope(jobs(args.checkout)))
