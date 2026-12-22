"""Regenerate a public admission certificate from the pinned corpus and POS directory."""
import argparse
from array import array
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

from audit_pack import require
from paired_geometry import capture, sparse, wanted
from paired_scope import MANIFEST, direct, pinned, postings
from prepare import digest
from source_fences import BATCH_WORDS, MIN_ROWS, NET_POOL, posting, sources, words
from source_subsets import enumerate_plans


BASE = Path(__file__).resolve().parents[2] / "results/wd-native-routing/fences.json"
SEAL = "daa8d3fa042b7fb478e0250cd345f42f0c2d0ae4702897dc645c9897dfb83e01"


def signature(rows):
    return digest(json.dumps(rows, separators=(",", ":")).encode())


def little(values):
    if sys.byteorder == "little" and values.typecode == "Q" and values.itemsize == 8:
        return values
    converted = array("Q", values)
    if sys.byteorder != "little":
        converted.byteswap()
    return converted


def verify(pool, axis, table, proof, terms, traces):
    """Reject schema or identity drift. The original sparse cache predates read-call counts."""
    raw = BASE.read_bytes()
    reference = json.loads(raw)
    require(digest(raw) == SEAL and reference["manifest"] == MANIFEST, "wrong routing proof")

    def geometry(receipt):
        data = {k: receipt[k] for k in ("store", "dictionary", "iris", "resolved")}
        data["pos"] = {k: v for k, v in receipt["pos"].items() if k != "crc_reads"}
        return data

    basis = geometry(reference["proof"])
    require(geometry(proof) == basis, "changed geometry")
    pos = basis["pos"]
    keys = {k for case in pool for k in wanted(case)[0]}
    resolved = {k for k in keys if all(t in terms for t in k)}
    require(len(keys) == pos["prefix_count"] and len(resolved) == pos["resolved"]
            and set(traces) == table.keys() == resolved, "missing or extra posting")
    require(len(axis) == pos["frames"] + 1 and axis.itemsize == 8, "wrong physical offset count")
    records = []
    fences = sha256()
    postings_by_key = {}
    for key in sorted(resolved):
        ids = tuple(terms[t] for t in key)
        b = table[key]
        records.append([ids, b.lo, b.hi, b.first, b.stop])
        flat = traces[key]
        fences.update(len(flat).to_bytes(8, "little"))
        fences.update(little(flat))
        postings_by_key[key] = posting(ids, b, flat, pos["triples"])
        require(all(0 < axis[j+1] - axis[j] <= 6171 for j in range(b.first, b.stop)),
                "invalid selected frame size")
    require(signature(records) == pos["ranks_sha256"], "changed posting ranks")
    tools = {name: digest(Path(__file__).with_name(name).read_bytes()) for name in (
        "paired_geometry.py", "paired_scope.py", "packed_terms.py", "packed_oracle.py", "prepare.py",
        "factor_scope.py", "source_screen.py", "source_fences.py", "source_subsets.py")}
    tools["verify_frames.py"] = digest((Path(__file__).resolve().parents[1] / "verify_frames.py").read_bytes())
    identity = dict(baseline=SEAL, manifest=MANIFEST, geometry=basis, tools=tools,
                    offsets_sha256=digest(little(axis)), fences_sha256=fences.hexdigest())
    return identity, postings_by_key


def groups(pool):
    """Each set contains distinct mandatory (predicate, object) restrictions on one subject."""
    for case in pool:
        left = postings(direct(case)[0])
        grouped = defaultdict(set)
        for subject, p, o in left:
            grouped[subject].add((p, o))
        for subject in sorted(grouped):
            restrictions = grouped[subject]
            if len(restrictions) >= 2:
                yield case.category, sorted(restrictions)


def audit(families, axis, table, postings_by_key, candidates):
    """Report all stages including discarded keys and possible subplans with fewer operands."""
    shapes = defaultdict(Counter)
    eligible = [p for p in postings_by_key.values() if p]
    domain = dict(min_rows=MIN_ROWS, batch_words=BATCH_WORDS, mask_limit=NET_POOL//2,
                  large=len(eligible), dense_possible=sum(p.rows >= 2*p.width for p in eligible),
                  dense_and_fit=sum(p.rows >= 2*p.width and p.mask_floor <= NET_POOL//2 for p in eligible))
    effects = Counter()
    rows, visits = [], defaultdict(list)
    for i, (category, keys) in enumerate(families):
        shape = Counter(groups=1)
        known = [k for k in keys if k in table]
        large = [postings_by_key[k] for k in known if postings_by_key[k]]
        shape.update(known=int(len(known) == len(keys)),
                     empty=int(any(table[k].lo == table[k].hi for k in known)),
                     all_large=int(len(large) == len(keys)))
        possible, mandatory = sources(large)
        shape.update(skew_full=int(bool(possible) and len(large) == len(keys)),
                     skew_subset=int(bool(possible)))
        for key in (category, "all"):
            shapes[key].update(shape)
        if not possible:
            continue
        low, high = mandatory
        # This is an observed property of this frozen corpus. Refuse
        # transfer if a new cohort lacks a common forced interval.
        require(low <= high, "missing common interval")
        width = words(low, high)
        effects.update(groups=1, possible_sources=len(possible),
                       width_possible=int(width <= BATCH_WORDS))
        for side in possible:
            require((i, side.origin) in candidates, "extra source placement")
            core = side.enclosed(low, high)
            first, stop = core.interior
            mandatory_bytes = axis[stop] - axis[first]
            enclosing_bytes = axis[side.stop] - axis[side.first]
            require(0 <= mandatory_bytes <= enclosing_bytes, "invalid compulsory interior")
            effects.update(density_possible=int(side.rows >= 2 * side.width),
                           mask_fit_possible=int(side.mask_floor <= NET_POOL//2),
                           single_possible=int(min(width, core.rows) <= BATCH_WORDS),
                           full_bytes=enclosing_bytes, core_bytes=mandatory_bytes)
            visits[side.origin].append((first, stop))
            rows.append((side.rows, side.width, width, side.mask_floor, core.rows, mandatory_bytes, enclosing_bytes))
    require(rows, "empty comparison")
    require(len(rows) == len(candidates), "missing source placement")
    densest = max(Fraction(n, w) for n, w, *_ in rows)
    margins = dict(max_rows_per_word=[densest.numerator, densest.denominator],
                   min_density_deficit=min(2*w-n for n, w, *_ in rows),
                   min_common_words=min(r[2] for r in rows), min_mask_bytes=min(r[3] for r in rows),
                   min_interior_bytes=min(r[5] for r in rows))
    effects.update(keys=len(visits), repeated_keys=sum(len(v) > 1 for v in visits.values()))
    return dict(keys=domain, shapes=shapes, operands=effects, margins=margins,
                records_sha256=signature(rows)), visits


def evaluate(pool, axis, table, proof, terms, traces):
    identity, by_key = verify(pool, axis, table, proof, terms, traces)
    families, membership = [], Counter()
    for case in pool:
        found = list(groups([case]))
        membership[str(len(found))] += 1
        families.extend(found)
    check, candidates = enumerate_plans(families, table, traces, proof["pos"]["triples"])
    counts, visits = audit(families, axis, table, by_key, candidates)
    require(check["min_density_deficit"] == counts["margins"]["min_density_deficit"]
            and check["min_common_words"] >= counts["margins"]["min_common_words"], "inconsistent bounds")
    return dict(source=identity, queries=len(pool), groups_per_query=membership, subsets=check, **counts), visits


def extract(source, store):
    pool = pinned(source)
    native, groups, identity = capture(pool, store)
    terms, samples = sparse(store, groups, identity, 0)
    report, visits = evaluate(pool, native[0], groups[0], identity, terms, samples[0][0])
    return report, native[0], visits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    args = parser.parse_args()
    result, _, _ = extract(args.source, args.store)
    print(json.dumps(result, sort_keys=True, indent=2))
