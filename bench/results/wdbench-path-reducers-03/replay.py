"""Offline checks for one completed experiment. Arithmetic requires both complete phases."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import zlib

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "wdbench-path-reducers-02"
DESIGN = "41404fc8881487a46af61850c44297e51fa8a8c34e773bfaaff4ee38b8da0f21"
PRIOR = "542bbfa1ee5994e459d6602e10564ba380648edd3587964096829f8aade9cb09"
SOURCES = {
    "controls": (
        "17b7feeed083ab1602061e9c1f525ad46c5bf9623bb8424c9fbe2b4affd9df00",
        ("freeze.py", "panel.py", "score.py", "CROSSOVER.md", "frozen/registration.json",
         "frozen/schedule.json", "frozen/assignments.tsv"),
    ),
    "records": (
        "a88c63201df729e9ef3bf7250e761466501f445c5918a6ee7edf6fee21f73e6d",
        ("six_design.py", "six_metrics.py"),
    ),
}
FILES = ("README.md", "replay.sh", "replay.py", "report.py", "tests.py", "screens.txt",
         "diagnostic.json.gz", "timing.json.gz")
TABLES = ("coverage", "pairs", "interactions", "within", "screens", "sessions", "posthoc")
HEADER = bytes.fromhex("1f8b08000000000002ff")
LIMIT = 2 << 20


def require(condition, why):
    if not condition:
        raise ValueError(why)


def read(path, pin=None):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= LIMIT, "file")
    raw = path.read_bytes()
    if pin is not None:
        require(sha256(raw).hexdigest() == pin, "file digest")
    return raw


def seal(files):
    return "".join(f"{sha256(raw).hexdigest()}  {k}\n"
                   for k, raw in sorted(files.items())).encode("ascii")


def packet(pin):
    tables = HERE / "tables"
    require(tables.is_dir() and not tables.is_symlink(), "table directory")
    wanted = set(FILES) | {f"tables/{key}.tsv" for key in TABLES}
    found = {file.relative_to(HERE).as_posix() for d in (HERE, tables) for file in d.iterdir()}
    require(found == wanted | {"SHA256SUMS", "tables"}, "packet members")
    raw = {key: read(HERE / key) for key in wanted}
    require(read(HERE / "SHA256SUMS", pin) == seal(raw), "packet digest")
    require(sha256(raw["screens.txt"]).hexdigest() == PRIOR, "screen definitions")
    return raw


def sources():
    """Verify just the files reused from the earlier public release before import."""
    require(__debug__, "assertions required")
    for folder, (pin, names) in SOURCES.items():
        root = BASE / folder
        manifest = read(root / "SHA256SUMS", pin).decode("ascii")
        digests = {key: h for h, key in (line.split("  ") for line in manifest.splitlines())}
        for key in names:
            read(root / key, digests[key])
        sys.path.append(str(root))
    import six_design
    import score

    fixed = BASE / "controls" / "frozen"
    reg = json.loads(read(fixed / "registration.json", DESIGN))
    program = score.schedule()
    for name, raw, key in (("schedule.json", score.encode(program), "schedule_sha256"),
                           ("assignments.tsv", score.planned_calls(program), "assignments_sha256")):
        require(read(fixed / name, reg[key]) == raw, "frozen positions")
    for name, h in reg["source_hashes"].items():
        read(fixed.parent / name, h)
    require(reg["parent_public_manifest"] == SOURCES["records"][0], "parent registration")
    return program, six_design, score


def decode(blob, encode):
    require(len(blob) <= LIMIT and blob.startswith(HEADER), "gzip header")
    reader = zlib.decompressobj(wbits=31)
    raw = reader.decompress(blob, LIMIT + 1)
    require(reader.eof and not reader.unused_data and len(raw) <= LIMIT, "gzip member")
    data = json.loads(raw.decode("ascii"))
    require(raw == encode(data), "canonical JSON")
    return data


def inspect(data, program, fields, scorer):
    """Apply the earlier field allowlists with the crossover's variable pass lengths."""
    fields.exact(data, "diagnostic timing")
    for phase in ("diagnostic", "timing"):
        ledger = data[phase]
        fields.exact(ledger, "status accepted stage reason calls sessions activation")
        require(ledger["accepted"] is True and ledger["status"] == "complete"
                and ledger["stage"] == "closed" and ledger["reason"] is None, "incomplete phase")
        sessions, calls, traces = (ledger[k] for k in ("sessions", "calls", "activation"))
        require(all(type(v) is list for v in (sessions, calls, traces)), "phase arrays")
        gate = phase == "diagnostic"
        counts = (len(sessions), len(calls), len(traces))
        require(counts == ((6, 24, 24) if gate else (72, 360, 0)), "denominators")
        profiles = {}
        cursor = hits = 0
        jobs = [s for s in program if s["phase"] == phase]
        for s, job in zip(sessions, jobs, strict=True):
            start = cursor
            for cache, ordinal, case in scorer.assignments(job):
                q = calls[cursor]
                fields.check_call(q, s, job, cache, ordinal, case)
                if gate:
                    hits += fields.admission(q, traces[cursor], profiles)
                cursor += 1
            fields.check_session(s, job, calls[start:cursor])
            require(s["healthy"] is True, "unhealthy session")
        require(cursor == len(calls) and hits == (4 if gate else 0), "phase coverage")
    return scorer.score(program, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--pin", help="externally retained SHA-256 of SHA256SUMS")
    parser.add_argument("--score", action="store_true", help="print the full frozen score JSON")
    args = parser.parse_args()
    raw = packet(args.pin)
    program, fields, scorer = sources()
    data = {p: decode(raw[p + ".json.gz"], scorer.encode) for p in ("diagnostic", "timing")}
    result = inspect(data, program, fields, scorer)
    sys.path.insert(0, str(HERE))
    import report
    import tests

    tables = report.tables(data, result)
    require(set(tables) == set(TABLES), "derived table set")
    for name, content in tables.items():
        require(raw["tables/" + name + ".tsv"] == content, "derived table")
    tests.run(program, fields, scorer, decode, inspect)
    if args.score:
        sys.stdout.buffer.write(scorer.encode(result))
    else:
        print("24/24 diagnostic matches and four admissions. 360/360 timing matches in 72 sessions.")
        print("Verified both primary estimates, all 16 contrasts, seven tables and synthetic checks.")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, ArithmeticError, ImportError, IndexError, KeyError, OSError,
            RecursionError, TypeError, ValueError, zlib.error):
        sys.exit("Withheld. Check packet, sibling release, assignments, grades and arithmetic.")
