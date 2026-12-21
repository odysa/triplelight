"""Matched phase controls for cold native call covers on generated synthetic RDF."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from audit_pack import require
from packed_terms import lookup
from paired_cover import Cover
from paired_dual import certify
from paired_interval import solve
from paired_report import CALLS
from paired_route import CAP
from paired_scan import Role, catalog, measure, typed
from prepare import digest

REVISION = "6970eab1b94a4c56be38da709698a2d6f0930c3f"
TARGET = (b"<urn:p:m>", b"<urn:o:m>")
WIDTH = 256
GROUPS = 24
GAP = 2048
CAPS = (CAP, 1024)


def designs():
    uniform = [WIDTH] * GROUPS
    yield "aligned", WIDTH, uniform
    yield "pos", WIDTH // 2, uniform
    for label, short, long in (("osp", 0, GROUPS - 1), ("switch", GROUPS - 1, 11), ("return", 0, 11)):
        groups = uniform.copy()
        groups[short] -= WIDTH // 2
        groups[long] += WIDTH // 2
        yield label, WIDTH // 2, groups
    yield "alternating", WIDTH // 2, [WIDTH // 2, 3 * WIDTH // 2] * (GROUPS // 2)


def fixture(shift, groups):
    """All designs have identical dictionaries and one triple per subject."""
    data = bytearray()
    expected = []
    serial = filler = 0

    def append(p, o):
        nonlocal serial
        s = f"<urn:s:{serial:05d}>".encode("ascii")
        serial += 1
        data.extend(b" ".join((s, p, o, b".\n")))
        return s

    for i, count in enumerate(groups):
        if i:
            for _ in range(GAP):
                append(b"<urn:p:z>", b"<urn:o:a>" if filler < shift else b"<urn:o:z>")
                filler += 1
        for _ in range(count):
            expected.append(append(*TARGET))
    require(len(expected) == WIDTH * GROUPS and filler == (GROUPS - 1) * GAP, "unbalanced fixture")
    return data, expected


def trial(orders, reference, call, cap, read_common):
    columns = [order.column for order in orders]
    weights = []
    route = solve(columns, call, cap, emit=weights.append)
    checks = certify(columns, route.cover, weights, call, cap)

    def entire(role):
        return tuple(bytearray([int(r == role)]) * len(c) for r, c in enumerate(columns))

    masks = [entire(r) for r in (0, 1)]
    costs = [Cover(0, x).physical(columns, cap).score(call) for x in masks]
    plans = {"pos": (masks[0], (0,)), "osp": (masks[1], (1,)),
             "cheapest": (masks[int(costs[1] < costs[0])], (0, 1)), "cover": (route.cover.chosen, (0, 1))}
    scans = {k: measure(orders, selected, metadata, cap, call, reference, read_common())
             for k, (selected, metadata) in plans.items()}
    require([scans[k]["warm"] for k in plans] == costs + [min(costs), route.score],
            "issued reads differ from predicted price")
    for label, row in scans.items():
        require(row["directory_bytes"] == sum(orders[i].metadata()["directory"] for i in plans[label][1]),
                "directory-open bytes differ")
    return dict(call=call, cap=cap, stats=route.stats, constraints=checks, dual=sum(weights), plans=scans)


def build(exe, root, source, subjects, adaptive):
    work = root / ("v6" if adaptive else "v5")
    work.mkdir()
    store = work / "db"
    env = dict(RAYON_NUM_THREADS="1", TMPDIR=str(work))
    if adaptive:
        env["TL_ADAPTIVE"] = "all"
    command = [exe, "build-disk", source, store, "--build-external", "--parallel-load=1", "--build-memory-mb=256"]
    process = subprocess.run(command, cwd=work, capture_output=True, env=env, timeout=120)
    if process.returncode:
        raise RuntimeError(process.stderr.decode("utf-8", "replace"))
    manifest = (store / "MANIFEST").read_bytes()
    require(manifest[:10] == b"RDFSNAP6\x1d\0" and len(manifest) == 170, "expected four native orders")
    words, identity = lookup(store / "dictionary.unified", set(subjects) | set(TARGET))
    require(bytes.fromhex(identity) == manifest[10:42], "wrong dictionary")
    terms = {words[s]: s for s in subjects}
    expected = [words[s] for s in subjects]
    require(expected == sorted(terms), "dictionary lost lexical subject order")
    answer = typed(subjects)
    reference = expected, terms, answer
    key = tuple(words[w] for w in TARGET)
    files = {file.name: dict(bytes=file.stat().st_size, sha256=digest(file.read_bytes()))
             for file in sorted(store.iterdir())}

    def read_common():
        return catalog(store, manifest, TARGET, key)

    with ExitStack() as stack:
        version = b"RDFIDX06" if adaptive else b"RDFIDX05"
        orders = [Role(store, stack, i, key, manifest, version) for i in (0, 1)]
        require(all(role.index.count == WIDTH * GROUPS + GAP * (GROUPS - 1) for role in orders),
                "unexpected triple count")
        return dict(files=files, dictionary=identity, answer=answer, adaptive=adaptive,
                    orders=[r.metadata() for r in orders], common=read_common(),
                    prices=[trial(orders, reference, call, cap, read_common) for cap in CAPS for call in CALLS])


def run(release, scratch):
    require((release / "revision").read_text().strip() == REVISION, "wrong builder revision")
    exe = (release / "triplelight").resolve()
    report = []
    for label, shift, groups in designs():
        with TemporaryDirectory(dir=scratch.resolve()) as temp:
            source = Path(temp) / "graph.nt"
            data, subjects = fixture(shift, groups)
            source.write_bytes(data)
            builds = [build(exe, Path(temp), source, subjects, adaptive) for adaptive in (False, True)]
            report.append(dict(name=label, shift=shift, groups=groups, triples=len(data.splitlines()),
                               source_sha256=digest(data), bytes=len(data), builds=builds))
    require(len({b["files"]["dictionary.unified"]["sha256"] for row in report for b in row["builds"]}) == 1,
            "dictionary control changed")
    return dict(builder=REVISION, binary=digest(exe.read_bytes()), gap=GAP, query="SELECT ?s WHERE { ?s <urn:p:m> <urn:o:m> }",
                graphs=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.release, args.scratch), indent=2, sort_keys=True))
