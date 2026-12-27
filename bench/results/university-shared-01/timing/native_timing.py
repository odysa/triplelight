"""Replay the released request panel on verified full native images. Timing is opt-in."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ANALYSIS = runpy.run_path(str(HERE / "replay.py"))
R = ANALYSIS["R"]
check = R["require"]
IMAGES = dict(shared="fused", standalone="single", pages="pages", grouped="group")
FILTER_TAGS = {
    "five filters": "fixed",
    "nested labels": "nested",
    "wide postings": "broad",
    "two targets": "repeated",
    "seven filters": "cross",
    "conflict": "conflict",
    "absent label": "impossible",
    "advisor then type": "mixed",
    "residual then advisor": "residual",
    "type then advisor": "reverse",
    "duplicate filter": "self",
    "different leaf": "leaf",
}


def digest(path):
    check(path.is_file() and not path.is_symlink(), "expected regular file " + path.name)
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path, value):
    with path.open("x") as f:
        print(json.dumps(value, sort_keys=True, indent=2, allow_nan=False), file=f)


def tag(family):
    if family.startswith("role "):
        _, role, kind = family.split()
        return (
            "p"
            + role
            + "_"
            + {"direct": "local", "perturbation": "perturb", "anchor": "anchor"}[kind]
        )
    if family in ("sentinel", "empty"):
        return "boundary" if family == "sentinel" else family
    name, extent = family.rsplit(" ", 1)
    return FILTER_TAGS[name] + str(("full", "point", "neighborhood").index(extent))


def encode(row):
    """Restore the original fixed-width triples, including padding and explicit misses."""
    op, axis = row["operation"], row["order"]
    args = list(map(int, row["arguments"].split()))
    values = list(map(int, row["expected"].split()))
    R["request"](op, axis, row["family"], args, values)
    width = 3 if op in ("seek", "scan") else 2 if op == "at" else 1
    if op == "intersection":
        op = "join"
        fields = [6, *args[:2], 0, (len(args) - 2) // 2, *args[2:]]
    elif op in ("at", "lower"):
        fields = [("SO", "OS").index(axis), *args, *([0] if op == "at" else []), 0]
    else:
        if op.startswith("prefix"):
            op = "pre" + op[-1]
            size = int(op[-1])
        else:
            size = 1 if op == "seek" else 17
        fields = [R["ORDERS"].index(axis), *args, size]
    payload = [len(values) // width]
    for j in range(0, len(values), width):
        payload.extend(values[j : j + width] + [0] * (3 - width))
    return " ".join(map(str, [row["id"], tag(row["family"]), op, *fields, "|", *payload]))


def panel(directory):
    _, counts, terms = R["catalog"](ROOT)
    cases, _, _, _ = R["workload"](directory, counts, terms)
    paths = R["intersections"](directory, cases, R["preflight"](directory))
    with (directory / "requests.csv").open(encoding="ascii", newline="") as f:
        text = "".join(encode(row) + "\n" for row in csv.DictReader(f))
    return text, paths


def check_output(arm, image, paths, lines):
    _, wire, retained = image
    expected = [f"IMAGE {wire} {retained} {R['ROWS']}"]
    for i in range(R["N"]):
        if (arm, i) in paths:
            row = paths[arm, i]
            counts = [
                row[k] for k in ("same_body", "fallback", "ordinals", "ranks", "conflicts", "leaps")
            ]
            expected.append(" ".join(map(str, ["JOIN", i, *counts])))
    expected.append(f"OK {R['N']}")
    check(
        len(expected) == R["OPS"]["intersection"] + 2 and lines == expected,
        "preflight mismatch " + arm,
    )


def frames(folder, report, archive):
    ledger = json.loads((ROOT / "ledger.json").read_bytes())
    trial = ledger["trials"]["observed"]
    check(
        report["profile"] == "observed" and report["rows"] == R["ROWS"], "need full observed images"
    )
    check(
        report["unit_passes"] == len(ledger["unit_cases"]) and report["zstd_sha256"] == archive,
        "build provenance mismatch",
    )
    check(report["replay_sha256"] == trial["transcript_sha256"], "different image transcript")
    images = {}
    for arm, key in IMAGES.items():
        item = trial["layouts"][key]
        image = folder / "images" / (key + ".bin")
        identity = dict(wire=image.stat().st_size, sha256=digest(image))
        check(
            identity == report["images"][key] == {k: item[k] for k in identity},
            "image mismatch " + arm,
        )
        images[arm] = image, item["wire"], item["resident"]
    return images


def stage(out, source):
    src = ROOT / "src"
    check({p.name: digest(p) for p in src.glob("*.rs")} == source, "reader changed")
    old = b"fn main() {\n    trial::run()\n}"
    new = b"mod meter;\nfn main() {\n    let _ = trial::run as fn();\n    meter::run()\n}"
    for name in source:
        data = (src / name).read_bytes()
        if name == "base.rs":
            check(data.count(old) == 1, "unexpected driver")
            data = data.replace(old, new)
        with (out / name).open("xb") as f:
            f.write(data)
    shutil.copyfile(HERE / "meter.rs", out / "meter.rs")


def prepare(out, lib, report, images):
    stage(out, json.loads((ROOT / "lineage.json").read_bytes())["native_sources"])
    data = out / "data"
    data.mkdir()
    for name in ("requests.csv", "preflight.csv", "intersections.csv", "records.py", "replay.py"):
        shutil.copyfile(HERE / name, data / name)
    tasks, paths = panel(data)
    with (out / "cases.txt").open("x", encoding="ascii", newline="") as f:
        f.write(tasks)
    tmp = out / "tmp"
    tmp.mkdir()
    env = dict(
        os.environ,
        TMPDIR=str(tmp),
        LC_ALL="C",
        RUSTUP_TOOLCHAIN="1.100.0",
        RUSTUP_NO_INSTALL_TOOLCHAIN="1",
        RUSTUP_AUTO_INSTALL="0",
        RAYON_NUM_THREADS="1",
        LLVM_PARALLEL_COMPILE_JOBS="1",
    )

    def run(label, args):
        dest = out / (label + ".out")
        error = out / (label + ".err")
        with dest.open("xb") as f, error.open("xb") as g:
            result = subprocess.run(args, stdout=f, stderr=g, cwd=out, env=env, timeout=900)
        check(result.returncode == 0 and not error.stat().st_size, "inspect logs for " + label)
        return dest.read_text().splitlines()

    version = run("compiler", ["rustc", "-Vv"])
    check(
        version[0].startswith("rustc 1.100.0 ")
        and digest(out / "compiler.out") == report["compiler_sha256"],
        "use the native image compiler",
    )
    rust = [
        "rustc",
        "--edition",
        "2024",
        "-Ccodegen-units=1",
        "-Copt-level=3",
        "-Coverflow-checks=yes",
        "-Dwarnings",
    ]
    run(
        "codec",
        [
            *rust,
            "--crate-type",
            "rlib",
            "--crate-name",
            "codec133",
            "codec133.rs",
            "-o",
            "libcodec133.rlib",
        ],
    )
    run(
        "build",
        [
            *rust,
            "--crate-name",
            "b133",
            "--extern",
            "codec133=libcodec133.rlib",
            "-Lnative=" + str(lib),
            "-lstatic=zstd",
            "base.rs",
            "-o",
            "reader",
        ],
    )
    proof = run("answers", [sys.executable, "-IB", HERE / "check_answers.py", data / "requests.csv"])
    check(proof == [f"OK {R['N']}"], "incomplete independent verification")
    for arm, (path, _, _) in images.items():
        lines = run("check-" + arm, [out / "reader", "check", path, out / "cases.txt", "0"])
        check_output(arm, images[arm], paths, lines)
    return data


def main(args):
    check(
        sys.version_info >= (3, 14)
        and sys.platform in ("darwin", "linux")
        and sys.byteorder == "little"
        and sys.maxsize == (1 << 63) - 1,
        "requires Python 3.14 on 64-bit little-endian macOS or Linux",
    )
    folder = args.images.resolve(strict=True)
    lib = args.zstd_lib.resolve(strict=True)
    out = args.out.resolve()
    check(
        not args.out.is_symlink()
        and not out.is_relative_to(ROOT)
        and not out.is_relative_to(folder),
        "choose a fresh private directory outside the release and the image run",
    )
    os.umask(0o077)
    out.mkdir(mode=0o700)
    with (folder / "report.json").open("rb") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = json.load(handle)
        archive = digest((lib / "libzstd.a").resolve(strict=True))
        original = json.loads((ROOT / "lineage.json").read_bytes())["original_toolchain"]
        check(
            archive == (args.zstd_sha256 or original["zstd_archive_sha256"]),
            "unverified static archive",
        )
        images = frames(folder, report, archive)
        data = prepare(out, lib, report, images)
        check(digest((lib / "libzstd.a").resolve(strict=True)) == archive, "library changed")
        tracked = [out / "reader", out / "cases.txt", out / "meter.rs", *sorted(data.iterdir())]
        signature = {f.name: digest(f) for f in tracked}
        save(out / "checked.json", dict(verified_per_layout=R["N"], files=signature))
        print("Independent answers agree. Four layouts passed preflight.")
        if not args.measure:
            return
        try:
            runpy.run_path(str(HERE / "measure.py"))["measure"](out, ANALYSIS, images)
            check(signature == {f.name: digest(f) for f in tracked}, "inputs changed")
            check(images == frames(folder, report, archive), "images changed")
            study = ANALYSIS["independent_clocks"](data, ROOT)
            result = ANALYSIS["report"](study)
            save(data / "results.json", result)
        except BaseException as exc:
            save(out / "incomplete.json", dict(error=type(exc).__name__, detail=str(exc)))
            raise
        print(json.dumps(result["summary"], sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, required=True, help="full native.py output directory")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--zstd-lib", type=Path, required=True)
    parser.add_argument("--zstd-sha256")
    parser.add_argument(
        "--measure", action="store_true", help="also run the 64-process timing schedule"
    )
    main(parser.parse_args())
