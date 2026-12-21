"""Test a necessary same-predicate condition on WDBench's frozen simple/both cohort."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from freeze import FULL, SIMPLE, cases, digest, emit, manifest
from observe import STATIC_SHA256

STATIC = Path(__file__).resolve().parents[3] / "results/crj-reference/static.json"
PREFIX = b"SELECT * WHERE { "


def screen(query):
    """Parse only the link, simple closure and sequence grammar in the pinned candidates."""
    if not query.startswith(PREFIX) or not query.endswith(b" }"):
        raise ValueError("unexpected projection")
    body = query[len(PREFIX):-2]
    tokens = re.findall(rb"<[^<>\s]+>|\?x[0-9]+|[()/*+.]", body)
    if b"".join(tokens) != b"".join(body.split()):
        raise ValueError("unsupported token")
    stream = iter(tokens)
    look = next(stream, None)

    def take(expected=None):
        nonlocal look
        token = look
        if token is None or (expected is not None and token != expected):
            raise ValueError("unsupported candidate syntax")
        look = next(stream, None)
        return token

    def fixed():
        endpoint = take()
        if endpoint.startswith(b"<"):
            return True
        if endpoint.startswith(b"?"):
            return False
        raise ValueError("unsupported endpoint")

    def path():
        if look == b"(":
            take()
            items = path()
            while look == b"/":
                take()
                items.extend(path())
            take(b")")
        else:
            predicate = take()
            if not predicate.startswith(b"<"):
                raise ValueError("unsupported predicate")
            items = [("link", predicate)]
        if look in (b"*", b"+"):
            if len(items) != 1 or items[0][0] != "link":
                raise ValueError("unexpected compound closure")
            items = [("star" if take() == b"*" else "plus", items[0][1])]
        return items

    links, closures = [], []
    while look is not None:
        first = fixed()
        atoms = path()
        last = fixed()
        for i, (kind, predicate) in enumerate(atoms):
            if kind == "link":
                # Lowered internal sequence endpoints are fresh variables.
                one_fixed = (first and i == 0) != (last and i + 1 == len(atoms))
                links.append(predicate if one_fixed else None)
            else:
                closures.append((kind, predicate))
        if look is not None:
            take(b".")
    return len(links), [k for k, _ in closures], any(p in links for _, p in closures)


def audit(root):
    pool = cases(root, "full")
    source = digest((json.dumps(manifest(pool, "full"), indent=2) + "\n").encode())
    raw = STATIC.read_bytes()
    if source != FULL or digest(raw) != STATIC_SHA256 or len(pool) != 2658:
        raise ValueError("different WDBench snapshot")
    frozen = json.loads(raw)
    if frozen["manifest_sha256"] != source or [q.key for q in pool] != list(frozen["records"]):
        raise ValueError("changed cases")
    site_counts = Counter()
    candidates, shared = [], []
    counts = 0
    for case in pool:
        if not case.query.startswith(PREFIX):
            raise ValueError("unexpected wrapper")
        counts += bool(re.search(rb"\bcount\s*\(", case.query, re.IGNORECASE))
        row = frozen["records"][case.key]
        both = [s for s in row["sites"] if s in {f"{op}/both" for op in SIMPLE}]
        if not both:
            continue
        links, kinds, hit = screen(case.query)
        if links != row["triples"] or kinds != [s.split("/")[0] for s in row["sites"]]:
            raise ValueError("screen disagrees with parsed algebra")
        candidates.append(case.key)
        site_counts.update(both)
        if hit:
            shared.append(case.key)
    return dict(format="wd-source-credit-v1", manifest_sha256=source, static_sha256=STATIC_SHA256,
                select_all=len(pool), count_queries=counts, simple_both=site_counts,
                candidates=candidates, same_predicate=shared)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    evidence = audit(args.source)
    if args.save:
        emit(args.receipt, evidence)
    elif json.loads(args.receipt.read_bytes()) != evidence:
        raise ValueError("changed WDBench screen")
