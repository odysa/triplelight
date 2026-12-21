"""Expression boundary cases separate equality, identity and expression errors."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from answers import XSD, signature, unique
import windows
from audit import policy
from prepare import digest, require
import reference
from runtime import Measured, controls, options, session, storage
from trial import BINS, FLAGS, query_args, release
from equality import typed


OPS = {"eq": "?l = ?r", "ne": "?l != ?r", "lt": "?l < ?r", "le": "?l <= ?r",
       "gt": "?l > ?r", "ge": "?l >= ?r", "same": "sameTerm(?l, ?r)",
       "inside": "?l IN (?r)", "outside": "?l NOT IN (?r)"}
PAIRS = {
    "int_decimal": ("01", "integer", "1.0", "decimal"),
    "decimal_double": ("0.1", "decimal", "1.0E-1", "double"),
    "float_int_boundary": ("16777217", "integer", "16777216", "float"),
    "double_int_boundary": ("9007199254740993", "integer", "9007199254740992", "double"),
    "signed_zero": ("-0.0E0", "double", "0.0E0", "double"),
    "infinities": ("-INF", "float", "INF", "double"),
    "nan": ("NaN", "double", "NaN", "double"),
    "mixed_nan": ("NaN", "float", "3.0", "decimal"),
    "invalid_int": ("bad", "integer", "bad", "integer"),
    "invalid_decimal": ("bad", "decimal", "bad", "decimal"),
    "invalid_double": ("bad", "double", "bad", "double"),
    "invalid_int_valid": ("bad", "integer", "1", "integer"),
    "wrong_range": ("-1", "unsignedByte", "-1", "unsignedByte"),
    "spaced_int": (" 1 ", "integer", "1", "integer"),
    "valid_boolean": ("1", "boolean", "true", "boolean"),
    "spaced_boolean": (" false ", "boolean", "0", "boolean"),
    "invalid_boolean": ("bad", "boolean", "bad", "boolean"),
    "invalid_boolean_valid": ("bad", "boolean", "true", "boolean"),
    "datetime_offset": ("2020-01-01T00:00:00Z", "dateTime", "2019-12-31T19:00:00-05:00", "dateTime"),
    "datetime_later": ("2020-01-01T00:00:00Z", "dateTime", "2019-12-31T19:00:01-05:00", "dateTime"),
    "datetime_missing_zone": ("2020-01-01T00:00:00", "dateTime", "2020-01-01T00:00:00Z", "dateTime"),
    "datetime_fraction": ("2020-01-01T00:00:00.1Z", "dateTime", "2020-01-01T00:00:00.100Z", "dateTime"),
    "invalid_datetime": ("2023-02-29T12:00:00Z", "dateTime", "2023-02-29T12:00:00Z", "dateTime"),
    "time_offset": ("12:00:00Z", "time", "13:00:00+01:00", "time"),
    "invalid_date": ("2023-02-29", "date", "2023-02-29", "date"),
    "invalid_time": ("29:00:00", "time", "29:00:00", "time"),
    "date_offset": ("2001-01-01Z", "date", "2001-01-01+00:00", "date"),
    "time_fraction": ("12:00:00.1Z", "time", "12:00:00.100Z", "time"),
    "time_later": ("12:00:00Z", "time", "13:00:01+01:00", "time"),
    "invalid_float": ("bad", "float", "bad", "float"),
    "invalid_int_other": ("bad", "integer", "worse", "integer"),
    "invalid_datetime_other": ("2023-02-29T12:00:00Z", "dateTime", "invalid", "dateTime"),
    "opaque_same": ("x", "opaque", "x", "opaque"),
    "opaque_other": ("x", "opaque", "y", "opaque"),
}


def request(name, source):
    x, a, y, b = PAIRS[name]
    fields = " ".join(f"({expr} AS ?{name})" for name, expr in OPS.items())
    if source == "graph":
        return f"SELECT {fields} WHERE {{ <urn:{name}> <urn:left> ?l . <urn:{name}> <urn:right> ?r }}"
    return f"SELECT {fields} WHERE {{ VALUES (?l ?r) {{ ({typed(x, a)} {typed(y, b)}) }} }}"


def graph():
    lines = []
    for name, (left, first, right, second) in PAIRS.items():
        lines += [f"<urn:{name}> <urn:left> {typed(left, first)} .",
                  f"<urn:{name}> <urn:right> {typed(right, second)} ."]
    return ("\n".join(lines) + "\n").encode()


def vector(body):
    obj = json.loads(body, object_pairs_hook=unique)
    require(sorted(obj["head"]["vars"]) == sorted(OPS), "unexpected result columns")
    row, = obj["results"]["bindings"]
    require(row.keys() <= OPS.keys(), "unknown binding")
    result = []
    for name in OPS:
        if name not in row:
            result.append("E")
            continue
        term = row[name]
        require(term["type"] == "literal" and term["datatype"] == XSD + "boolean", "expected boolean")
        result.append({"true": "Y", "false": "N", "1": "Y", "0": "N"}[term["value"]])
    return "".join(result)


def assignments(window):
    if window:
        yield from windows.queries()
    else:
        for source in ("values", "graph"):
            for name in PAIRS:
                yield source, name, request(name, source)


def compare(mode, binary, limits, engine, window):
    with session(mode, binary, limits, reference.Reference if mode == "ref" else Measured) as subject:
        for source, name, text in assignments(window):
            wire = text.encode()
            result, body = subject.ask(wire)
            result.pop("ref_rows", None)
            if body is not None:
                result["body_sha256"] = sha256(body).hexdigest()
                try:
                    if window:
                        result["answer"] = signature("windows", body)
                    else:
                        result["vector"] = vector(body)
                except (ValueError, TypeError, KeyError):
                    result["status"] = "invalid_answer"
            yield dict(engine=engine, mode=mode, source=source, case=name,
                       request=sha256(wire).hexdigest(), result=result)


def manifest(window):
    data = windows.graph() if window else graph()
    return dict(graph=sha256(data).hexdigest(), operators=[] if window else list(OPS),
                count=len(data.splitlines()))


def run(args, folder):
    src = folder / "comparison.nt"
    src.write_bytes(windows.graph() if args.windows else graph())
    info = manifest(args.windows)
    require(info["graph"] == digest(src), "fixture changed")
    yield info
    if args.java:
        meta, commands = reference.subjects(args.java, src, src)
        yield dict(subjects=meta)
        with controls({}):
            for engine, command in commands.items():
                yield from compare("ref", command, options(info["count"], reference.TIMEOUT), engine, args.windows)
    else:
        name, path = args.release
        binaries = Path(path)
        require(name in ("main", "system"), "unknown policy")
        meta = release(name, binaries, pin=args.revision)
        settings = policy() if name == "system" else {"build": {}, "query": {}}
        yield dict(subjects=meta, policy=settings)
        store = folder / "store"
        with controls(settings["build"]):
            storage.measure(name, [binaries / "triplelight", "build-disk", src, store, *FLAGS])
        with controls({}):
            storage.measure(name, [binaries / "triplelight", "verify", store])
        with controls(settings["query"]):
            limits = query_args(info["count"], store, settings["query"])
            for mode, exe in BINS.items():
                yield from compare(mode, binaries / exe, limits, name, args.windows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--java", type=Path)
    source.add_argument("--release", nargs=2, metavar=("LABEL", "FOLDER"))
    parser.add_argument("--revision")
    parser.add_argument("--windows", action="store_true")
    args = parser.parse_args()
    with args.output.open("x") as out, TemporaryDirectory() as temp:
        for event in run(args, Path(temp)):
            print(json.dumps(event, sort_keys=True, separators=(",", ":")), file=out, flush=True)
