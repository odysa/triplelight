"""Aggregate applicability of independent star counts. Never emits query text or case identifiers."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from prepare import cases, digest, manifest

MANIFEST = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
RECEIPTS = {
    "sweep7-ids.json": "e94e18de5e54574ff9538835a9b4904e7aa6aef91023b6009576c5caa356967c",
    "sweep7-ids-counts.json": "0fc0540154e0636361a5cd5caf0dcc1e6588ce0175181df8d6f809094c4f4245",
    "derived.json": "e98c84dc0dfa205dad4458d822d9e193e789a92fe3aace4593fce7dd00420aee",
}
TOKEN = re.compile(rb'\s*(\?x[0-9]+|<[^>]*>|"(?:\\.|[^"\\])*"(?:@[a-zA-Z0-9-]+|\^\^<[^>]*>)?|a\b|\.|OPTIONAL|\{|\})')


def require(ok):
    if not ok:
        raise ValueError("input outside the pinned benchmark grammar or receipt contract")


def parse(query):
    """Parse the two frozen file grammars. This is not a general SPARQL parser."""
    require(query.startswith(b"SELECT * WHERE { ") and query.endswith(b" }"))
    body = query.removeprefix(b"SELECT * WHERE { ").removesuffix(b" }").strip()
    pos, seq = 0, []
    while pos < len(body):
        m = TOKEN.match(body, pos)
        require(m)
        seq.append(m[1])
        pos = m.end()

    def group(start, top=False):
        left, arms = [], []
        while start < len(seq):
            token = seq[start]
            start += 1
            if token == b".":
                continue
            if token == b"}":
                require(not top)
                return left, arms, start
            if token == b"OPTIONAL":
                require(start < len(seq) and seq[start] == b"{")
                atoms, nested, start = group(start + 1)
                arms.append((atoms, nested))
            elif token == b"{":
                require(not left and not arms)
                left, arms, start = group(start)
            else:
                require(not arms and start + 1 < len(seq))
                left.append((token, seq[start], seq[start + 1]))
                start += 2
        require(top)
        return left, arms, start

    left, arms, _ = group(0, True)
    return left, arms


def variables(atom):
    return [v for v in atom if v.startswith(b"?")]


def center(atoms):
    common = set.intersection(*(set(variables(a)) for a in atoms))
    freq = Counter(v for a in atoms for v in variables(a))
    return any(freq[c] == len(atoms) and all(c == v or n == 1 for v, n in freq.items())
               for c in common)


def labels(left, optionals):
    if any(nested for _, nested in optionals):
        return ["nested"]
    arms = [a for a, _ in optionals]
    all_atoms = left + [a for arm in arms for a in arm]
    if not left or any(not arm for arm in arms):
        return ["unanchored"]
    if any(a[1].startswith(b"?") or not variables(a)
           or len(set(variables(a))) != len(variables(a)) for a in all_atoms):
        return ["excluded-term"]
    groups = []
    for atom in all_atoms:
        component = set(variables(atom))
        for found in groups.copy():
            if found & component:
                component |= found
                groups.remove(found)
        groups.append(component)
    if len(groups) == 1:
        if (arms and center(all_atoms) and all(len(variables(a)) == 1 for a in left)
                and all(len(arm) == 1 and len(variables(arm[0])) == 2 for arm in arms)):
            result = ["anchored-unary"]
            if len(arms) <= 4:
                result.append("short-anchored-unary")
            if len(all_atoms) <= 16:
                result += ["eligible", "eligible-optional"]
            return result
        if arms and left and len(all_atoms) <= 16 and center(all_atoms):
            return ["eligible", "eligible-optional", "other-optional-star"]
        return ["connected-other"]
    has_join = False
    for keys in groups:
        mandatory = [a for a in left if set(variables(a)) <= keys]
        applicable = [arm for arm in arms if any(set(variables(a)) & keys for a in arm)]
        if any(not set(variables(a)) <= keys for arm in applicable for a in arm):
            return ["cross-group"]
        if not mandatory:
            return ["unanchored"]
        if not center(mandatory + [a for arm in applicable for a in arm]):
            return ["non-star"]
        has_join |= len(mandatory) > 1
    if not arms and not has_join:
        return ["singleton-product"]
    return ["optional-product" if arms else "joined-product", "new-product"] + (
        ["eligible"] if len(all_atoms) <= 16 else [])


def pinned(root):
    pool = cases(root, "full")
    require(digest((json.dumps(manifest(pool, "full"), indent=2) + "\n").encode()) == MANIFEST)

    return pool


def relevant(pool):
    return [c for c in pool if c.category in ("multiple_bgps", "opts")]


def mirror(query):
    require(query.startswith(b"SELECT * WHERE { ") and query.endswith(b" }"))
    return query.replace(b"SELECT * WHERE", b"SELECT (COUNT(*) AS ?n) WHERE", 1)


def observations_for(pool, folder):
    def observations(name, mode):
        data = (folder / name).read_bytes()
        require(digest(data) == RECEIPTS[name])
        return json.loads(data)["modes"][mode]

    ids = observations("sweep7-ids.json", "ids")["outcomes"]
    ref = observations("derived.json", "jena")["outcomes"]
    sizes = observations("sweep7-ids-counts.json", "ids")["series"]["row_counts"]
    require(set(ids) == set(ref) == {c.key for c in pool})
    by_case = dict(zip(ids, sizes, strict=True))
    for key, answer in ids.items():
        n = by_case[key]
        if isinstance(answer, list):
            require(n == answer[0])
        else:
            require((n is not None) == (answer in ("oversized_rows", "oversized_bytes", "unsupported_bnode")))
    return ids, ref, by_case


STRATA = ("anchored-unary", "other-optional-star", "joined-product", "optional-product")


def screen(pool, folder):
    _, _, sizes = observations_for(pool, folder)
    candidates = relevant(pool)
    for kind in STRATA:
        selected = []
        for c in sorted(candidates, key=lambda item: item.rank):
            tags = labels(*parse(c.query))
            if kind in tags and "eligible" in tags and sizes[c.key] is not None:
                selected.append((kind, c, sizes[c.key]))
                if len(selected) == 5:
                    break
        require(len(selected) == 5)
        yield from selected


def census(root, folder):
    pool = pinned(root)
    ids, ref, by_case = observations_for(pool, folder)
    groups = defaultdict(list)
    for c in relevant(pool):
        for key in [c.category] + labels(*parse(c.query)):
            groups[key].append(c)

    for kind, c, _ in screen(pool, folder):
        groups["screen"].append(c)
        groups[f"screen-{kind}"].append(c)

    def status(x):
        return "ok" if isinstance(x, list) else x

    def stats(cohort):
        failed = [c for c in cohort if status(ids[c.key]) in ("memory_limit", "timeout")]
        known = [by_case[c.key] for c in cohort if by_case[c.key] is not None]

        def signatures(make_query):
            return digest(b"".join(sorted(bytes.fromhex(digest(make_query(c.query))) for c in cohort)))

        return dict(assigned=len(cohort), cohort=signatures(lambda q: q), mirrors=signatures(mirror),
                    statuses=Counter(status(ids[c.key]) for c in cohort),
                    failed=len(failed), jena_on_failures=Counter(status(ref[c.key]) for c in failed),
                    known_answers=len(known), known_rows=sum(known))

    return dict(manifest=MANIFEST, reports=RECEIPTS,
                groups={label: stats(cohort) for label, cohort in groups.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pinned", type=Path)
    parser.add_argument("receipts", type=Path)
    args = parser.parse_args()
    print(json.dumps(census(args.pinned, args.receipts), indent=2, sort_keys=True))
