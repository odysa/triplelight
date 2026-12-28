"""Standalone arithmetic and admissibility checks for the sealed six-arm projection."""
import argparse
from copy import deepcopy
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import six_design as design
import six_tables as tables
from six_design import encode, require


KIT = ("README.md", "replay.py", "six_design.py", "six_metrics.py", "six_tables.py")
LIMIT = 2 << 20
MANIFEST = "SHA256SUMS"


def pack(packet):
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=buf, mode="wb", mtime=0) as stream:
        stream.write(encode(packet))
    return buf.getvalue()


def payload(data):
    require(len(data) <= LIMIT and data[:10] == b"\x1f\x8b\x08\0\0\0\0\0\x02\xff", "gzip header")
    z = zlib.decompressobj(wbits=31)
    plain = z.decompress(data, LIMIT+1)
    require(z.eof and not z.unused_data and len(plain) <= LIMIT, "gzip member")
    return plain


def decode_data(data):
    plain = payload(data)
    value = json.loads(plain.decode("ascii"))
    require(plain == encode(value), "canonical ledger")
    return value


def fixed():
    r = encode(design.schedule())
    require(sha256(r).hexdigest() == design.SCHEDULE, "frozen schedule")
    return {"schedule.json":r, "experiment.json":tables.compact(design.EXPERIMENT)}


def inputs(diagnostic, timing):
    return {**fixed(), "diagnostic.json.gz":pack(diagnostic), "timing.json.gz":pack(timing)}


def members(diagnostic, timing):
    return {**inputs(diagnostic, timing), **tables.outputs(diagnostic, timing)}


def seal(files):
    return "".join(sha256(data).hexdigest()+"  "+key+"\n"
                   for key,data in sorted(files.items())).encode("ascii")


def read(root, key):
    src = root/key
    require(src.is_file() and not src.is_symlink() and src.stat().st_size <= LIMIT, "file")
    return src.read_bytes()


def exact_tree(root, keys):
    require(root.is_dir() and not root.is_symlink(), "packet")
    sub = root/"tables"
    require(sub.is_dir() and not sub.is_symlink(), "tables")
    wanted = set(keys) | {MANIFEST,"tables"}
    found = {file.relative_to(root).as_posix() for parent in (root,sub) for file in parent.iterdir()}
    require(found == wanted, "unexpected members")


def review(root=HERE, pin=None):
    index = read(root, MANIFEST)
    if pin is not None:
        require(sha256(index).hexdigest() == pin, "manifest identity")
    raw = {name:read(root,name) for name in ("diagnostic.json.gz","timing.json.gz")}
    diagnostic, timing = map(decode_data, raw.values())
    files = {**fixed(), **tables.outputs(diagnostic,timing)}
    exact_tree(root, list(files)+list(KIT)+list(raw))
    for key,data in files.items():
        require(read(root,key) == data, "derived output")
    bundle = {**files, **raw, **{key:read(root,key) for key in KIT}}
    require(index == seal(bundle), "file digest")
    return diagnostic, timing


def self_test(diagnostic, timing):
    """One negative control per change. Run only against already verified data."""
    def damage(rows, key, value):
        rows[0][key] = value

    def event(d, op):
        return next(e for t in d["activation"] for e in t["events"] if e["op"] == op)

    dmods = [
        lambda d: damage(d["calls"], "answer", 1),
        lambda d: damage(d["sessions"], "status", "flagged"),
        lambda d: damage(d["calls"], "native_ns", 1),
        lambda d: damage(d["calls"], "worker", True),
        lambda d: damage(d["calls"], "reference", "mismatch"),
        lambda d: damage(d["calls"], "peak_bytes", 0),
        lambda d: damage(d["activation"], "admitted", ["chain"]),
        lambda d: damage(d["activation"], "declines", ["group"]),
        lambda d: event(d,"power")["counters"].update(power_steps=1<<21),
        lambda d: event(d,"group")["counters"].update(prefixes=1),
        lambda d: event(d,"chain").update(input=0),
        lambda d: d["activation"].pop(),
    ]
    tmods = [
        lambda t: t["calls"].pop(),
        lambda t: t.update(accepted=not t["accepted"]),
        lambda t: t["sessions"].reverse(),
        lambda t: damage(t["calls"], "ordinal", 0),
        lambda t: damage(t["calls"], "cache", "repeat"),
        lambda t: damage(t["calls"], "native_ns", -1),
        lambda t: damage(t["calls"], "status", "missing"),
        lambda t: damage(t["sessions"], "resident_before", 1),
        lambda t: damage(t["sessions"], "assigned", 6),
    ]
    for phase,changes,source in (("diagnostic",dmods,diagnostic), ("timing",tmods,timing)):
        for change in changes:
            data = deepcopy(source)
            change(data)
            try:
                design.validate(phase,data)
            except ValueError:
                continue
            raise ValueError("undetected negative control")
    return len(dmods) + len(tmods)


def expand(root, destination, diagnostic, timing):
    target = destination.resolve()
    require(root != target and root not in target.parents, "output inside packet")
    files = tables.outputs(diagnostic,timing)
    if timing["accepted"]:
        full = tables.statistics(timing)
        files["clocks.json"] = tables.compact(full["summary"])
        files["primary.json"] = tables.compact([x for x in full["contrasts"] if x["primary"]])
        for key in ("pairs","contrasts","carry"):
            files[key+".jsonl"] = b"".join(map(encode, full[key]))
    destination.mkdir(mode=0o700)
    (destination/"tables").mkdir(mode=0o700)
    for key,data in files.items():
        with (destination/key).open("xb") as fp:
            fp.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pin", help="externally retained SHA256 of the manifest")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--output", type=Path, help="new directory outside this packet")
    a = parser.parse_args()
    d,t = review(pin=a.pin)
    if a.self_test:
        print("Alterations rejected", self_test(d,t))
    if a.output is not None:
        expand(HERE,a.output,d,t)
    n = tables.inventory(t)
    print("Diagnostic 72/72 with 12 admissions.")
    print("Timed observed matches", str(n["observed_matches"])+"/864.", "Panel", t["status"]+".")
    return 0 if t["accepted"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, OverflowError, IndexError, RecursionError,
            ArithmeticError, OSError, zlib.error):
        sys.exit("Packet verification or output failed.")
