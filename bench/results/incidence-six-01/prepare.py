"""Verify an externally sealed Linux run and remove machine-specific identifiers."""

import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit as a

need, read, digest = a.need, a.read, a.digest


def index(path, seal):
    need(path.resolve(strict=True) == path and digest(path) == a.hash_value(seal),
         "manifest commitment")
    result = {}
    for line in path.read_text("ascii").splitlines():
        value, raw = line.split("  ", 1)
        name = raw.removeprefix("./")
        need(re.fullmatch("[a-zA-Z0-9_.-]+", name) and name not in (".", "..")
             and name not in result, "unsafe or duplicate manifest entry")
        result[name] = a.hash_value(value)
    return result


def authenticated(directory, names, name):
    path = directory / name
    need(path.resolve(strict=True) == path and path.is_file() and digest(path) == names[name],
         "private receipt digest")
    return path


def archive_members(path, expected):
    """Verify in place. No archive paths are ever extracted."""
    with tarfile.open(path, "r:gz") as packed:
        for member, name in zip(packed, expected, strict=True):
            need(member.isfile() and member.name == name, "archive order or member")
            with packed.extractfile(member) as stream:
                need(hashlib.file_digest(stream, "sha256").hexdigest() == expected[name],
                     "archived content")


def archive(root, files, build):
    record = (root / "RECORD").read_bytes()
    inventory = a.inventory(record, files, build)
    need(root.name == "check655", "expected check655 archive tree")
    for name in inventory:
        authenticated(root.parent, inventory, name)
    path = authenticated(root.parent, {"r655-private.tar.gz": a.ARCHIVE}, "r655-private.tar.gz")
    archive_members(path, inventory)
    return record


def build_record(root, record, base):
    book = index(root / "RECORD", record)
    counts = {}
    for role, program, total in (("reader", "all", 64), ("transform", "reorder", 5)):
        for step in ("build", "suite", "test"):
            label = program + "-" + step
            need(book[label + ".rc"] == a.sha(b"0\n") and book[label + ".err"] == a.sha(b""),
                 "compiler or suite failed")
        log = authenticated(root, book, program + "-test.log").read_text()
        need(re.search(fr"^test result: ok\. {total} passed; 0 failed; 0 ignored; 0 measured; "
                       r"0 filtered out;", log, re.M) and
             len(re.findall(r"^test .* \.\.\. ok$", log, re.M)) == total, "test inventory")
        counts[role] = total
    return dict(record=record, reader=book["all"], transform=book["reorder"],
                feed=base.provenance["feed_binary"], tests=counts)


def prior_identity(previous, base):
    files = index(previous / "whole01-CAPTURE", base.previous)
    earlier = read(authenticated(previous / "whole01", files, "plan.json"))["inputs"]
    need(earlier["feed"]["sha256"] == base.provenance["feed_binary"] and
         earlier["proof"]["sha256"] == base.provenance["calibration"] and
         earlier["verify"]["sha256"] == a.DEPENDENCIES["feed/verify.py"], "previous inputs")
    return earlier


def check_plan(plan, earlier, build, base):
    a.shape(plan, ("inputs", "scope", "n", "limits", "mem"))
    fields = {k: plan[k] for k in plan if k != "inputs"}
    a.same(fields, dict(scope="whole", n=a.N, limits=a.LIMITS, mem=[a.AS] * 2), "plan")
    inputs = plan["inputs"]
    a.shape(inputs, ("snapshot", "feed", "proof", "boot", "verify", "rect", "sort", "bench"))
    for k in ("snapshot", "feed", "proof", "boot", "verify"):
        a.same(inputs[k], earlier[k], "different input identity")
    a.shape(inputs["snapshot"], base.files)
    for name, metadata in inputs["snapshot"].items():
        need(len(metadata) == 5 and metadata[0] == base.files[name]["size"], "input sizes")
    a.same(inputs["bench"], dict(sha256=a.DRIVER, bytes=(a.ROOT / "capture.py").stat().st_size),
           "capture identity")
    for field, role in (("rect", "reader"), ("sort", "transform")):
        a.same(inputs[field], dict(sha256=build[role], bytes=a.integer(inputs[field]["bytes"], 1)),
               "wrong binary")


def commands(suite, graph, order):
    z = suite.parent
    frame = z / "seg01/whole01/graph.seg"
    pipeline = []
    if order not in a.FOLDED:
        source = a.REORDER.get(order, order)
        pipeline.append([str(z / "seg01/build/fullfeed"), str(graph), source])
        if order in a.REORDER:
            pipeline.append(["/usr/bin/prlimit", "--fsize=4294967296:4294967296",
                             "--as=2147483648:2147483648", "--", str(suite / "reorder"),
                             source, str(a.N)])
    pipeline.append([str(suite / "all"), *a.LIMITS, "segment", "all", str(frame), order])
    return pipeline


def routing(directory, base):
    first = read(directory / "verify-SPO.plan")["commands"]
    suite = PurePosixPath(first[-1][0]).parent
    graph = PurePosixPath(first[0][1])
    need(all(p.is_absolute() and ".." not in p.parts for p in (suite, graph))
         and suite.name == "check655" and suite != graph, "launch layout")
    caches = {}
    for order in a.ORDERS:
        label = "verify-" + order
        plan = read(directory / (label + ".plan"))
        a.same(plan, dict(label=label, deadline=a.TIMEOUT, commands=commands(suite, graph, order),
                          cache=base.cache(order)), "cache or pipeline mismatch")
        caches[order] = plan["cache"]
    return caches


def console(directory, docs):
    lines = (directory / "exp.log").read_text("ascii").splitlines()
    need(len(lines) == 3 * len(a.ORDERS), "unexpected console transcript")
    for i, order in enumerate(a.ORDERS):
        label = "verify-" + order
        start, usage, verdict = lines[3*i:3*i+3]
        need(re.fullmatch(label + r" cold verified True [0-2]\d:[0-5]\d:[0-5]\d", start),
             "cold start omitted")
        doc = docs[label + ".usage"]
        exits = [(child["returncode"], child["rss"]) for child in doc["processes"]]
        seconds = round(doc["elapsed_ns"] / 1e9, 3)
        need(usage == f"{label} {seconds} {exits}", "console usage")
        reader = docs[f"{label}-{len(exits)-1}.err"]
        expected = ("verified", order, a.EMITTED, doc["match"]["sha256"],
                    reader["open_ns"], reader["scan_ns"])
        need(verdict == " ".join(map(str, expected)), "console witness")


def capture_files(root, seal):
    table = index(root / "six01-CAPTURE", seal)
    need(a.sha(a.manifest(table)) == seal and table.get("capture.py") == a.DRIVER, "capture seal")
    directory = root / "six01"
    need(directory.resolve(strict=True) == directory, "capture root")
    for name in table:
        authenticated(directory, table, name)
    for path in directory.iterdir():
        if path.name == "scratch":
            need(not path.is_symlink() and path.is_dir() and not any(path.iterdir()),
                 "unexpected scratch contents")
        else:
            need(path.name in table, "unexpected unsealed file")
    return directory, table


def failure(directory, files, seal, record):
    code = (directory / "exp.rc").read_bytes()
    need(re.fullmatch(rb"[1-9][0-9]{0,2}\n", code), "expected a nonzero exit")
    tail = (directory / "exp.err").read_text(errors="replace").splitlines()
    last = tail[-1] if tail else ""
    reason = "other"
    for item in ("TimeoutError", "worker failed", "output mismatch near", "disk not available",
                 "inexact cache policy", "swap count", "swap memory", "drift", "peer stream hash",
                 "residual scratch", "input image", "swap checksum", "clocks", "input size"):
        if item in last:
            reason = item
            break
    matched = re.fullmatch(r"RuntimeError: output mismatch near ([0-9]+)", last)
    order_state = {}
    usage = {}
    for order in a.ORDERS:
        tag = "verify-" + order
        order_state[order] = ("receipt" if tag + ".verification" in files else
                              "started" if tag + ".plan" in files else "no plan")
        name = tag + ".usage"
        if name in files:
            try:
                doc = read(directory / name)
                usage[order] = dict(elapsed_ns=a.integer(doc["elapsed_ns"]),
                                    codes=[a.integer(w["returncode"], -255, 255)
                                           for w in doc["processes"]])
            except (ValueError, KeyError, TypeError):
                usage[order] = None
    return dict(status="incomplete", exit=int(code), reason=reason, usage=usage,
                matching_prefix_bytes=int(matched[1]) if matched else None,
                orders=order_state, capture=seal, record=a.hash_value(record), files=files)


def documents(directory, files):
    return {k: read(directory / k) for k in files if k == "summary.json" or
            (k.startswith("verify-") and not k.endswith(".plan"))}


def project(root, previous, base, record, capture, out, *, historical=True):
    need(not out.exists() and not out.is_symlink(), "fresh output required")
    directory, files = capture_files(root, capture)
    if files["exp.rc"] != a.sha(b"0\n"):
        index(root / "RECORD", record)
        packet = failure(directory, files, capture, record)
        out.mkdir()
        (out / "failure.json").write_bytes(a.wire(packet))
        return False
    need(files.keys() == a.filenames(), "incomplete inventory")
    build = build_record(root, record, base)
    if historical:
        book = archive(root, files, build)
    earlier = prior_identity(previous, base)
    check_plan(read(directory / "plan.json"), earlier, build, base)
    docs = documents(directory, files)
    cache = routing(directory, base)
    packet = dict(capture=files, documents=docs, cache=cache, build=build, prior_identity=True)
    pins = dict(record=record, capture=capture, build=a.sha(a.wire(build)), packet=a.sha(a.wire(packet)))
    outputs = a.review(base, packet, pins)
    console(directory, docs)
    if historical:
        outputs["build-record.txt"] = book
    out.mkdir()
    outputs.update({"pins.json": a.wire(pins), "receipts.json": a.wire(packet)})
    for name, value in outputs.items():
        (out / name).write_bytes(value)
    a.verify(base, out, historical=historical)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path, help="private parent of RECORD and six01-CAPTURE")
    parser.add_argument("previous", type=Path, help="private parent of whole01-CAPTURE")
    parser.add_argument("output", type=Path)
    parser.add_argument("--failed", nargs=2, metavar=("RECORD_SHA", "CAPTURE_SHA"),
                        help="retain a separate failed attempt using its external seals")
    parser.add_argument("--prior", type=Path, default=a.PRIOR)
    args = parser.parse_args()
    record, capture = args.failed or (a.BUILD, a.CAPTURE)
    raw = args.raw.resolve(strict=True)
    if args.failed:
        need((raw / "six01/exp.rc").read_bytes() != b"0\n", "expected a failed attempt")
    if not project(raw, args.previous.resolve(strict=True),
                   a.Baseline(args.prior), record, capture, args.output):
        raise SystemExit("sealed failed attempt retained, no result table")
    print("Verified 86 archive members, both manifest levels and all six comparisons.")


if __name__ == "__main__":
    main()
