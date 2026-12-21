"""Count written native posting alternatives without emitting WDBench terms or case labels."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from factor_scope import MANIFEST, RECEIPTS, observations_for, parse, pinned, require
from prepare import FILES, REVISION, digest

HTTP = ("sweep7-http.json", "9e058f60dd314a0711e5440d3b65c548cc6a64b4c94dff52963cd889cc90c881")
PATH_TOKEN = re.compile(rb"\s*(\?x[0-9]+|<[^>]*>|\.|[()|^*+!?/])")
TERM = re.compile(rb"\?x[0-9]+|<[^>]*>")


def split_paths(query):
    """Segment the two frozen dot-delimited files. Never lower a property path to a triple."""
    require(query.startswith(b"SELECT * WHERE { ") and query.endswith(b" }"))
    body = query.removeprefix(b"SELECT * WHERE { ").removesuffix(b" }").strip()
    tokens, atoms = [], []
    opaque = pos = 0
    while pos < len(body):
        match = PATH_TOKEN.match(body, pos)
        require(match)
        pos = match.end()
        if match[1] != b".":
            tokens.append(match[1])
            if pos < len(body):
                continue
        require(len(tokens) >= 3 and TERM.fullmatch(tokens[0]) and TERM.fullmatch(tokens[-1]))
        if len(tokens) == 3:
            require(TERM.fullmatch(tokens[1]))
            atoms.append(tuple(tokens))
        else:
            middle = tokens[1:-1]
            require(all(t.startswith(b"<") or len(t) == 1 for t in middle)
                    and any(t.startswith(b"<") for t in middle))
            opaque += 1
        tokens.clear()
    require(opaque)
    return atoms, opaque


def direct(case):
    """Return mandatory triples, all written triples and number of opaque paths."""
    require(case.category in FILES)
    if case.category in ("paths", "c2rpqs"):
        atoms, opaque = split_paths(case.query)
        return atoms, atoms, opaque

    def flatten(atoms, arms):
        yield from atoms
        for child in arms:
            yield from flatten(*child)

    left, arms = parse(case.query)
    all_atoms = list(flatten(left, arms))
    require(all_atoms and all(TERM.fullmatch(t) for a in all_atoms for t in a))
    return left, all_atoms, 0


def shape(atom):
    return "".join("V" if t.startswith(b"?") else "I" for t in atom)


def postings(atoms):
    """Each subject remains a variable. Preserve repeats for the occurrence census."""
    return [a for a in atoms if shape(a) == "VII"]


def cases_by_shape(atoms):
    pos = postings(atoms)
    osp = [a for a in atoms if shape(a) == "IVI"]
    objects = [a for a in atoms if shape(a) == "VVI"]
    extension = {a[:2] for a in atoms if shape(a) == "VVV"}
    return {
        "pos": bool(pos),
        "osp": bool(osp),
        "object_only": bool(objects),
        "pos_osp": bool(pos and osp),
        "pos_osp_extension": any((x, q) in extension for x, _, _ in pos for _, q, _ in osp),
        "pos_object_only": bool(pos and objects),
        "pos_object_same_subject": any(x == y for x, _, _ in pos for y, _, _ in objects),
        "repeated_pos": len(pos) >= 2,
        "distinct_pos": len({(p, o) for _, p, o in pos}) >= 2,
        "shared_subject_distinct_objects": any(
            x == y and o != t for x, _, o in pos for y, _, t in pos),
        "shared_object_distinct_predicates": any(
            o == t and p != q for _, p, o in pos for _, q, t in pos),
    }


def evidence(cases, outcomes):
    ids, jena, counts, http = outcomes

    def status(answer):
        return "ok" if isinstance(answer, list) else answer

    def results(source):
        return Counter(status(source[c.key]) for c in cases)

    def comparison(a, b):
        pairs = [(a[c.key], b[c.key]) for c in cases if status(a[c.key]) == status(b[c.key]) == "ok"]
        return dict(typed_pairs=len(pairs), mismatches=sum(x != y for x, y in pairs))

    known = [counts[c.key] for c in cases if counts[c.key] is not None]
    return dict(assigned=len(cases), categories=Counter(c.category for c in cases),
                cohort=digest(b"".join(sorted(bytes.fromhex(digest(c.query)) for c in cases))),
                ids=results(ids), jena=results(jena), http=results(http), known_counts=len(known),
                rows=sum(known), ids_jena=comparison(ids, jena), http_jena=comparison(http, jena),
                ids_http=comparison(ids, http))


def observations(pool, receipts):
    filename, expected = HTTP
    raw = (receipts / filename).read_bytes()
    require(digest(raw) == expected)
    http = json.loads(raw)["modes"]["http"]["outcomes"]
    require(set(http) == {c.key for c in pool})
    return (*observations_for(pool, receipts), http)


def census(source, receipts):
    pool = pinned(source)
    outcomes = observations(pool, receipts)
    parsed = [(c, *direct(c)) for c in pool]

    def group(which):
        terms = defaultdict(Counter)
        cohorts = {name: [] for name in cases_by_shape([])}
        keys = set()
        for case, *parts in parsed:
            atoms = parts[which]
            terms[case.category].update(map(shape, atoms))
            keys.update((p, o) for _, p, o in postings(atoms))
            for name, hit in cases_by_shape(atoms).items():
                if hit:
                    cohorts[name].append(case)
        return dict(atoms=terms, distinct_keys=len(keys), distinct_objects=len({o for _, o in keys}),
                    groups={k: evidence(v, outcomes) for k, v in cohorts.items()})

    paths = Counter()
    for c, _, _, n in parsed:
        paths[c.category] += n
    return dict(revision=REVISION, files={k: sha for k, (_, sha) in FILES.items()},
                manifest=MANIFEST, receipts={**RECEIPTS, HTTP[0]: HTTP[1]}, all_queries=evidence(pool, outcomes),
                opaque=paths, mandatory=group(0), anywhere=group(1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("receipts", type=Path)
    args = parser.parse_args()
    print(json.dumps(census(args.source, args.receipts), indent=2, sort_keys=True))
