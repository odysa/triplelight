"""Generate the six PSO crossover graphs and verify complete SELECT bags."""

import argparse
import hashlib
import json
import re
import sys
from functools import lru_cache
from itertools import repeat
from pathlib import Path


LAYOUTS = tuple(
    f"{degree}_{placement}"
    for degree in ("uniform", "skew")
    for placement in ("alternate", "partial", "cluster")
)
PHASES = range(4)
SUBJECTS = 51_200
P_ROWS = 153_600
ANSWER_ROWS = 40_960
GROUPS = 512
P = "urn:cross:p"
W = "urn:cross:w"
DUMMY = "urn:cross:d"


def query(phase):
    if type(phase) is not int or phase not in PHASES:
        raise ValueError("unknown phase")
    return (
        "SELECT ?s ?o WHERE { "
        f"?s <urn:cross:q{phase}> <{DUMMY}> . ?s <{P}> ?o"
        " }\n"
    )


def _drives():
    """Visit subject slots in order. Empty slots get W and never drive a query."""
    for group in range(GROUPS):
        if group % 256 == 128:
            yield from repeat((), 256 * 40)
        for subgroup in range(4):
            if subgroup == 2:
                yield from repeat((), 40)
            swapped = (group // 128 + subgroup) % 4
            yield PHASES
            yield tuple(j for j in PHASES if j != swapped)
            yield (swapped,)
            yield PHASES
            yield PHASES


def _filler_start(group, placement):
    stripe, local = divmod(group, 256)
    base = stripe * 25_600
    if placement == "alternate" or (placement == "partial" and group % 8 == 0):
        # Local slots follow ten anchors. The second half follows the reserve.
        return base + local * 60 + (10_240 if local >= 128 else 0) + 10
    return base + 128 * 60 + local * 40


def triples(layout):
    """Keep the order of first visits to every term fixed across all layouts."""
    if layout not in LAYOUTS:
        raise ValueError("unknown layout")
    degree, placement = layout.split("_")
    yield "urn:cross:s00000", P, "urn:cross:o000000"

    # Seed all subjects before the movable P rows. Each filler has one W row
    # regardless of whether it also receives any P rows.
    anchors = []
    for number, phases in enumerate(_drives()):
        subject = f"urn:cross:s{number:05d}"
        if phases:
            anchors.append(subject)
            for phase in phases:
                yield subject, f"urn:cross:q{phase}", DUMMY
        else:
            yield subject, W, DUMMY

    # Object identities stay fixed as their physical PSO rows move.
    rank = 0
    for subject in anchors:
        for _ in range(5):
            if rank:
                yield subject, P, f"urn:cross:o{rank:06d}"
            rank += 1
    for group in range(GROUPS):
        start = _filler_start(group, placement)
        for i in range(40):
            count = 5 if degree == "uniform" else (161 if i == 0 else 1)
            subject = f"urn:cross:s{start + i:05d}"
            for _ in range(count):
                yield subject, P, f"urn:cross:o{rank:06d}"
                rank += 1
    if rank != P_ROWS:
        raise ValueError("unexpected P cardinality")


def _check_case(layout, phase):
    if layout not in LAYOUTS or type(phase) is not int or phase not in PHASES:
        raise ValueError("unknown layout or phase")


def _answer_pairs(phase):
    """Invert only the fixed anchor IDs, independently of the generated graph."""
    count = 0
    for anchor in range(10_240):
        subgroup, role = divmod(anchor, 5)
        quarter = anchor // 2_560
        selected = 2 if (subgroup + quarter) % 4 == phase else 1
        if role in (1, 2) and role != selected:
            continue
        # Count local slot runs and whole stripe reserves before this anchor.
        index = anchor + 40 * ((anchor + 10) // 20) + 10_240 * ((quarter + 1) // 2)
        subject = f"urn:cross:s{index:05d}"
        for obj in range(5 * anchor, 5 * anchor + 5):
            count += 1
            yield subject, f"urn:cross:o{obj:06d}"
    if count != ANSWER_ROWS:
        raise ValueError("unexpected answer cardinality")


def reference(layout, phase):
    _check_case(layout, phase)
    yield from _answer_pairs(phase)


def canonical(pairs):
    # Validated fixture IRIs contain no tabs or newlines. Retain all copies.
    return "".join(f"{s}\t{o}\n" for s, o in sorted(pairs)).encode("utf-8")


@lru_cache(maxsize=4)
def _phase_bag(phase):
    return canonical(_answer_pairs(phase))


def expected_bytes(layout, phase):
    _check_case(layout, phase)
    return _phase_bag(phase)


def receipt(layout, phase, bag):
    return {
        "layout": layout,
        "phase": phase,
        "rows": ANSWER_ROWS,
        "bag_sha256": hashlib.sha256(bag).hexdigest(),
    }


def unique_object(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError("duplicate JSON member")
        obj[key] = value
    return obj


SUBJECT = re.compile(r"urn:cross:s[0-9]{5}")
OBJECT = re.compile(r"urn:cross:o[0-9]{6}")


def iri(term, pattern):
    if (
        not isinstance(term, dict)
        or term.keys() != {"type", "value"}
        or term["type"] != "uri"
        or not isinstance(term["value"], str)
        or pattern.fullmatch(term["value"]) is None
    ):
        raise ValueError("expected a bound fixture IRI")
    return term["value"]


def bindings(payload):
    result = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_object)
    if not isinstance(result, dict) or result.keys() != {"head", "results"}:
        raise ValueError("expected a SPARQL SELECT response")
    head = result["head"]
    if (
        not isinstance(head, dict)
        or not head.keys() <= {"vars", "link", "version"}
        or head.get("version", "1.1") not in ("1.1", "1.2")
        or head.get("vars") not in (["s", "o"], ["o", "s"])
        or not isinstance(head.get("link", []), list)
        or not all(isinstance(v, str) for v in head.get("link", []))
    ):
        raise ValueError("expected exactly the s and o variables")
    results = result["results"]
    if not isinstance(results, dict) or results.keys() != {"bindings"}:
        raise ValueError("missing or ambiguous result bindings")
    rows = results["bindings"]
    if not isinstance(rows, list) or len(rows) != ANSWER_ROWS:
        raise ValueError("expected exactly 40960 bindings")
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {"s", "o"}:
            raise ValueError("missing or extra binding")
        yield iri(row["s"], SUBJECT), iri(row["o"], OBJECT)


def verify(layout: str, phase: int, payload: bytes) -> dict:
    """Compare complete canonical bags before returning a digest."""
    expected = expected_bytes(layout, phase)
    actual = canonical(bindings(payload))
    if actual != expected:
        raise ValueError("result bag differs from the fixed anchor oracle")
    return receipt(layout, phase, actual)


def emit_expected(layout, phase, out):
    out.write('{"head":{"vars":["s","o"]},"results":{"bindings":[')
    for i, (s, o) in enumerate(reference(layout, phase)):
        if i:
            out.write(",")
        row = {"s": {"type": "uri", "value": s}, "o": {"type": "uri", "value": o}}
        out.write(json.dumps(row, separators=(",", ":")))
    out.write("]}}\n")


def write(path, lines):
    digest = hashlib.sha256()
    with path.open("xb") as out:
        for line in lines:
            raw = line.encode("ascii")
            digest.update(raw)
            out.write(raw)
        return {"bytes": out.tell(), "sha256": digest.hexdigest()}


def generate(directory):
    files = {}
    directory.mkdir(parents=True, exist_ok=True)
    planned = [f"{layout}.nt" for layout in LAYOUTS]
    planned.extend(f"q{phase}.rq" for phase in PHASES)
    if any((directory / name).exists() for name in planned + ["expected.json"]):
        raise ValueError("fixture output already exists")
    for layout in LAYOUTS:
        name = f"{layout}.nt"
        lines = (f"<{s}> <{p}> <{o}> .\n" for s, p, o in triples(layout))
        files[name] = write(directory / name, lines)
    for phase in PHASES:
        name = f"q{phase}.rq"
        files[name] = write(directory / name, [query(phase)])
    manifest = {
        "files": files,
        "answers": [
            receipt(layout, phase, expected_bytes(layout, phase))
            for layout in LAYOUTS
            for phase in PHASES
        ],
    }
    with (directory / "expected.json").open("x", encoding="ascii", newline="\n") as out:
        json.dump(manifest, out, sort_keys=True, indent=2)
        out.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("generate").add_argument("directory", type=Path)
    for name in ("expected", "verify"):
        command = commands.add_parser(name)
        command.add_argument("layout", choices=LAYOUTS)
        command.add_argument("phase", type=int, choices=PHASES)
        if name == "verify":
            command.add_argument("srj", help="SPARQL Results JSON file or - for stdin")
    args = parser.parse_args()
    try:
        if args.command == "generate":
            generate(args.directory)
        elif args.command == "expected":
            emit_expected(args.layout, args.phase, sys.stdout)
        else:
            payload = (
                sys.stdin.buffer.read() if args.srj == "-" else Path(args.srj).read_bytes()
            )
            print(json.dumps(verify(args.layout, args.phase, payload), sort_keys=True))
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
