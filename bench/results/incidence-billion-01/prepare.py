"""Verify the frozen private collection and project two captures into anonymous tables."""

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r

need, read, digest = r.need, r.read, r.digest
INDEX = r.EVIDENCE
P = r.PINS


def manifest(base, path, commitment, excluded=()):
    need(path.is_file() and not path.is_symlink() and digest(path) == commitment, "receipt digest")
    result = {}
    for line in path.read_text("ascii").splitlines():
        h, text = line.split("  ", 1)
        r.hash_value(h)
        name = str(PurePosixPath(text))
        need(re.fullmatch(r"[.a-zA-Z0-9_/-]+", name) and not name.startswith("/")
             and ".." not in PurePosixPath(name).parts and name not in result, "receipt paths")
        result[name] = h
        if name not in excluded:
            file = base / name
            need(file.resolve() == file and file.is_file() and digest(file) == h, "file digest")
    need(set(excluded) <= result.keys(), "missing receipt entries")
    return result


def provenance(base):
    observed = manifest(base, base / "r628-OBS", INDEX["observations"])
    archive = base / "r628-private.tar.gz"
    need(not archive.is_symlink() and digest(archive) == INDEX["archive"], "archive digest")
    # Compare the files in place. Do not extract paths from the archive.
    inventory = {"r628-OBS": INDEX["observations"], **observed}
    with tarfile.open(archive, "r:gz") as packed:
        for item in packed:
            need(item.isfile() and item.name in inventory, "archive member")
            with packed.extractfile(item) as f:
                need(hashlib.file_digest(f, "sha256").hexdigest() == inventory.pop(item.name),
                     "archive member digest")
    need(not inventory, "archive incomplete")
    files = (base / "r628-paths0").read_bytes().split(b"\0")
    need(files[-1] == b"" and [s.decode("ascii") for s in files[:-1]] ==
         sorted(set(observed) - {"r628-paths0"}), "archive file list")
    record = manifest(base, base / "RECORD", INDEX["record"], ("build/fullfeed", "rect", "suite"))
    need("RECORD" in observed and record["rect"] == INDEX["rect"]
         and record["build/fullfeed"] == INDEX["feed_binary"]
         and record["build/input.sha256"] == INDEX["feed_inputs"]
         and record["build/toolchain"] == INDEX["toolchain"], "wrong build")
    runs = ("build", "rect", "suite", "tests")
    records = {}
    for name in runs:
        status = (base / (name + ".rc")).read_bytes()
        need(status == b"0\n", "compile or test failure")
        err = base / (name + ".err")
        records[name] = dict(exit=0, stderr_bytes=err.stat().st_size, stderr_sha256=digest(err))
    warnings = [line for line in (base / "build.err").read_text().splitlines()
                if line.startswith("warning:")]
    message = "warning: `package.homepage` is redundant with `package.repository`"
    need(warnings.count(message) == 8 and len(warnings) == 16
         and sum(s.endswith("(manifest) generated 1 warning") for s in warnings) == 8,
         "different build warnings")
    need("test result: ok. 52 passed; 0 failed;" in (base / "tests.log").read_text(),
         "missing original tests")
    for scope in r.SCOPES:
        prefix = scope + "01"
        directory = base / prefix
        name = prefix + "-CAPTURE"
        table = manifest(directory, base / name, P[scope]["capture"])
        need(name in observed and table["capture.py"] == P[scope]["driver"], "capture source")
        required = {"capture.py", "exp.err", "exp.log", "exp.rc", "plan.json", "summary.json",
                    "encode-1.out", "check-0.out", "extract-0.out"}
        for label in r.STAGES:
            required.update([label + ".plan", label + ".usage", label + "-0.err"])
            if label in r.STAGES[:3]:
                required.add(label + "-1.err")
        need(table.keys() == required, "unexpected or incomplete capture")
        need(all(observed.get(prefix + "/" + k) == v for k, v in table.items()), "scope seals")
        need((directory / "exp.rc").read_bytes() == b"0\n", "capture exit")
        for blank in ("exp.err", "encode-1.out", "extract-0.out"):
            need((directory / blank).stat().st_size == 0, "unexpected diagnostic or output")
    return dict(feed=record["build/fullfeed"], rect=record["rect"], results=records,
                manifest_warnings=warnings.count(message), tests_passed=52)


def input_receipt(plan, scope, built):
    stamp = plan["inputs"]
    need(plan["scope"] == scope and plan["limits"] == r.LIMITS and plan["n"] == P[scope]["rows"]
         and plan["cap"] == (1 if scope == "smoke" else 15) << 30, "scope plan")
    need(stamp["bench"]["sha256"] == P[scope]["driver"]
         and stamp["feed"]["sha256"] == built["feed"] and stamp["rect"]["sha256"] == built["rect"]
         and stamp["proof"]["sha256"] == INDEX["calibration"]
         and stamp["verify"]["sha256"] == digest(r.HERE / "feed/verify.py"), "input commitments")
    r.hash_value(stamp["boot"]["sha256"])
    need(set(stamp["snapshot"]) == set(r.FILES), "graph inventory")
    for name, meta in stamp["snapshot"].items():
        need(len(meta) == 5 and meta[0] == r.FILES[name]["size"], "snapshot length")
    return {k: v for k, v in stamp.items() if k != "bench"}


def invocation(plans, scope, selected):
    # Confirm original child commands before removing absolute host paths.
    batch = plans["encode"]["commands"]
    reader, store = map(PurePosixPath, batch[0][:2])
    exe = PurePosixPath(batch[1][0])
    need(reader.is_absolute() and store.is_absolute() and exe.is_absolute()
         and exe.name == "rect" and reader == exe.parent / "build/fullfeed", "launch layout")
    frame = str(exe.parent / (scope + "01") / "graph.seg")
    base = [str(exe), *r.LIMITS, "segment"]
    def feed(order):
        return [str(reader), str(store), order] + (["--smoke"] if scope == "smoke" else [])
    expected = {
        "encode": [feed("PSO"), [*base, "build", str(P[scope]["rows"]), frame,
                                  str((1 if scope == "smoke" else 15) << 30)]],
        "check": [[*base, "check", frame]],
        "extract": [[*base, "extract", frame, selected, "selected.bin"]],
    }
    for o in r.ORDERS:
        expected["compare-" + o] = [feed(o), [*base, "read", frame, o]]
    for name, plan in plans.items():
        need(plan["label"] == name and plan["deadline"] == 2400
             and plan["commands"] == expected[name], "unexpected command")


def producer(doc, order, scope):
    r.feed.check(doc)
    r.feed.slices(doc, r.CAL)
    need(doc["order"] == order and doc["rows"] == P[scope]["rows"], "wrong feed")
    for k, m in zip(r.ROLES, r.CAL["relations"], strict=True):
        need(doc[k]["id"] == str(m["predicate"]), "wrong property")
    keep = ("order", "rows", "bytes", "predicate_count", "sha256", "sum64", "xor64", "elapsed_ns",
            "batches")
    return dict({k: doc[k] for k in keep}, largest=doc["largest_predicate"]["rows"],
                calibration=[doc["predicates"][doc[k]["id"]]["sha256"] for k in r.ROLES])


def rows(directory, docs, selected):
    source, pso, pos = (docs[stage]["predicates"] for stage in r.STAGES[:3])
    names = dict(zip(selected.split(","), r.ROLES, strict=True))
    result = []
    lines = (directory / "check-0.out").read_bytes().splitlines()
    for i, (key, line) in enumerate(zip(sorted(source, key=int), lines, strict=True), 1):
        x = json.loads(line, object_pairs_hook=r.feed.unique)
        need(x["predicate"] == key, "directory key mismatch")
        left, right = pso[key], pos[key]
        values = (i, names.get(key, ""), source[key]["rows"], left["rows"], right["rows"], x["rows"],
                  left["groups"], right["groups"], left["max_degree"], right["max_degree"],
                  x["subject_memberships"], x["object_memberships"], x["subject_bytes"],
                  x["object_bytes"], x["subject_navigation"], x["object_navigation"], x["offset"],
                  x["length"])
        result.append(dict(zip(r.FIELDS, values, strict=True)))
    return result


def project(directory, scope):
    obj = read(directory / "summary.json")
    need(obj["image"]["bytes"] == obj["bytes"] == P[scope]["bytes"], "wrong byte count")
    prefix = ",".join(str(x["predicate"]) for x in r.CAL["relations"])
    need(obj["keys"] == prefix, "extraction roles")
    plans = {k: read(directory / (k + ".plan")) for k in r.STAGES}
    invocation(plans, scope, prefix)
    reports = {k: read(directory / (k + "-0.err")) for k in r.STAGES[:3]}
    stages = {}
    for label in r.STAGES:
        data = None
        if label in reports:
            report = reports[label]
            data = producer(report, "POS" if label.endswith("POS") else "PSO", scope)
            r.feed.compare(reports["encode"], report)
        i = int(data is not None)
        info = read(directory / f"{label}-{i}.err")
        stages[label] = dict(meter=read(directory / (label + ".usage")), feed=data,
                             reader=info, cache=plans[label]["cache"])
    slim = {k: obj[k] for k in r.CATALOG}
    return dict(slim, stages=stages, exit=0), rows(directory, reports, prefix)


def export(path, records):
    out = io.StringIO()
    writer = csv.DictWriter(out, r.FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    with path.open("xb") as dest, gzip.GzipFile(filename="", fileobj=dest, mode="wb", mtime=0,
                                                compresslevel=9) as gz:
        gz.write(out.getvalue().encode("ascii"))


def main(base, target):
    r.sources()
    base = Path(base).resolve(strict=True)
    built = provenance(base)
    docs, tables = {}, {}
    original = None
    for scope in r.SCOPES:
        folder = base / (scope + "01")
        plan = read(folder / "plan.json")
        identity = input_receipt(plan, scope, built)
        need(original is None or original == identity, "different boot or files")
        original = identity
        need(built.setdefault("limits", plan["mem"]) == plan["mem"], "address space change")
        docs[scope], tables[scope] = project(folder, scope)
    # Validate the closed public schema before releasing any fields.
    release = dict(build=built, scopes=docs, same_identity=True)
    target = Path(target)
    target.mkdir(mode=0o700)
    data = target / "data"
    data.mkdir()
    for scope in r.SCOPES:
        export(data / (scope + ".csv.gz"), tables[scope])
    (data / "receipts.json").write_text(json.dumps(release, indent=2, sort_keys=True) + "\n", "ascii")
    r.replay(data, target / "expected")


if __name__ == "__main__":
    main(*sys.argv[1:])
