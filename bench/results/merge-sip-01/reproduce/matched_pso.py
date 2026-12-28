"""Generate a matched PSO fixture and check complete IRI-only result bags."""

import argparse
import hashlib
import json
import re
import sys
from functools import lru_cache
from pathlib import Path


LAYOUTS = ("dense", "skew", "mixture")
PHASES = range(4)
SUBJECTS = 32_768
P_ROWS = 163_840
ANSWER_ROWS = 40_960
P = "urn:tl:P"
DUMMY = "urn:tl:dummy"


def query(phase):
    return (
        "SELECT ?s ?o WHERE { "
        f"?s <urn:tl:Q{phase}> <{DUMMY}> . ?s <{P}> ?o"
        " }\n"
    )


def triples(layout):
    """First visits to every IRI have the same order across layouts."""
    if layout not in LAYOUTS:
        raise ValueError("unknown layout")
    # Seed P ahead of Q, then intern subjects in numerical order.
    yield "urn:tl:s00000", P, "urn:tl:o000000"
    for subject in range(SUBJECTS):
        stripe, offset = divmod(subject, 512)
        phase = (offset - stripe) % 4
        yield f"urn:tl:s{subject:05d}", f"urn:tl:Q{phase}", DUMMY

    # The object IRI is the zero-based rank of the P row in PSO.
    rank = 0
    for subject in range(SUBJECTS):
        stripe, offset = divmod(subject, 512)
        skew = layout == "skew" or (layout == "mixture" and stripe % 8 >= 4)
        degree = (2049 if offset == 255 else 1) if skew else 5
        for _ in range(degree):
            if rank:
                yield f"urn:tl:s{subject:05d}", P, f"urn:tl:o{rank:06d}"
            rank += 1
    if rank != P_ROWS:
        raise ValueError("wrong generated predicate cardinality")


def reference(layout, phase):
    """Decode the owner of each P object without consuming the fixture."""
    if layout not in LAYOUTS or type(phase) is not int or phase not in PHASES:
        raise ValueError("unknown layout or phase")
    count = 0
    for rank in range(P_ROWS):
        stripe, local = divmod(rank, 2560)
        if layout == "dense" or (layout == "mixture" and (stripe // 4) % 2 == 0):
            owner = local // 5
        elif local < 255:
            owner = local
        elif local < 2304:
            owner = 255
        else:
            owner = local - 2048
        if owner % 4 == (stripe + phase) % 4:
            count += 1
            yield f"urn:tl:s{stripe * 512 + owner:05d}", f"urn:tl:o{rank:06d}"
    if count != ANSWER_ROWS:
        raise ValueError("wrong reference cardinality")


def canonical(pairs):
    # Validated fixture IRIs contain no tabs or newlines. Retain all copies.
    return "".join(f"{s}\t{o}\n" for s, o in sorted(pairs)).encode("utf-8")


@lru_cache(maxsize=12, typed=True)
def expected_bytes(layout, phase):
    return canonical(reference(layout, phase))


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


SUBJECT = re.compile(r"urn:tl:s[0-9]{5}")
OBJECT = re.compile(r"urn:tl:o[0-9]{6}")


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
    actual = canonical(bindings(payload))
    if actual != expected_bytes(layout, phase):
        raise ValueError("result bag differs from the rank oracle")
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
            payload = sys.stdin.buffer.read() if args.srj == "-" else Path(args.srj).read_bytes()
            print(json.dumps(verify(args.layout, args.phase, payload), sort_keys=True))
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
