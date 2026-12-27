"""Local create-only native replay. No package manager or network access."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"


def checked(value, message):
    if not value:
        raise ValueError(message)


def read(name):
    return json.loads((ROOT / name).read_bytes())


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main(args):
    lineage = read("lineage.json")
    ledger = read("ledger.json")
    toolchain = lineage["original_toolchain"]
    checked(sys.version_info >= (3, 14) and sys.platform in ("darwin", "linux"),
            "requires Python 3.14 and a supported POSIX system")
    checked(not args.rotate or args.full, "rotation is a full-scale counterfactual")
    checked({p.name: digest(p) for p in SRC.glob("*.rs")} == lineage["native_sources"],
            "native source set or digest changed")
    lib = args.zstd_lib.resolve(strict=True)
    archive = digest(lib / "libzstd.a")
    checked(archive == (args.zstd_sha256 or toolchain["zstd_archive_sha256"]),
            "unrecognized zstd archive, provide an independently verified digest")
    out = args.out.absolute()
    checked(not out.resolve().is_relative_to(ROOT), "choose a private directory outside the package")
    os.umask(0o077)
    out.mkdir(mode=0o700)
    tmp = out / "tmp"
    tmp.mkdir()
    env = dict(os.environ, TMPDIR=str(tmp), RUSTUP_TOOLCHAIN="1.100.0",
               RUSTUP_NO_INSTALL_TOOLCHAIN="1", RAYON_NUM_THREADS="1")
    peaks = {}

    def run(label, argv):
        result = out / (label + ".out")
        errors = out / (label + ".err")
        with result.open("xb") as f, errors.open("xb") as g:
            p = subprocess.Popen(argv, stdout=f, stderr=g, cwd=SRC, env=env)
            _, status, usage = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
        peaks[label] = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        with (out / (label + ".json")).open("x") as log:
            json.dump(dict(exit_code=p.returncode, peak_rss_bytes=peaks[label]), log)
        checked(p.returncode == 0 and errors.stat().st_size == 0,
                label + " failed or produced diagnostics, logs retained")
        return result

    compiler = run("compiler", ["rustc", "-Vv"])
    checked(compiler.read_text().startswith("rustc 1.100.0 "), "use rustc 1.100.0")
    generate = [sys.executable, "-IB", ROOT / "generate.py", out]
    if args.full:
        generate.append("--full")
    source = json.loads(run("generate", generate).read_bytes())
    checked(digest(out / "pages.bin") == source["feed_sha256"], "feed changed")
    feed = out / "pages.bin"
    if args.rotate:
        run("rotate", [sys.executable, "-IB", ROOT / "rotate.py", out])
        feed = out / "rotated.bin"
        checked(digest(feed) == lineage["rotation"]["feed_sha256"], "rotation changed")
    rust = ["rustc", "--edition", "2024", "-Ccodegen-units=1", "-Copt-level=3",
            "-Coverflow-checks=yes", "-Dwarnings"]
    codec = out / "libcodec133.rlib"
    run("codec", rust + ["--crate-name", "codec133", "--crate-type", "rlib",
                         "codec133.rs", "-o", codec])
    driver = rust + ["--crate-name", "b133", "--extern", f"codec133={codec}",
                     f"-Lnative={lib}", "-lstatic=zstd"]
    run("unit-build", driver + ["--test", "base.rs", "-o", out / "unit"])
    tests = run("unit", [out / "unit", "--test-threads=1"]).read_text()
    names = ledger["unit_cases"]
    checked(f"{len(names)} passed; 0 failed; 0 ignored;" in tests and
            all(f"test tests::{name} ... ok" in tests for name in names), "test coverage drift")
    run("driver-build", driver + ["base.rs", "-o", out / "driver"])
    frames = out / "images"
    replay = run("readback", [out / "driver", feed, frames])
    proof = replay.read_text()
    checked(proof.startswith("ZSTD 10507\n") and proof.endswith("OK\n"), "incomplete run")
    case = "reordered" if args.rotate else "observed"
    recorded = ledger["trials"][case]
    images = {p.stem: dict(wire=p.stat().st_size, sha256=digest(p)) for p in frames.glob("*.bin")}
    checked(set(images) == set(recorded["layouts"]), "image set differs")
    if args.full:
        for key, image in images.items():
            expected = recorded["layouts"][key]
            checked(all(image[k] == expected[k] for k in image), "image differs in " + key)
        checked(digest(replay) == recorded["transcript_sha256"],
                "wire images match but trace changed, inspect capacities and toolchain")
    result = dict(profile=case if args.full else "small", rows=source["rows"], images=images,
                  unit_passes=len(names), generator_peak_rss_bytes=peaks["generate"],
                  native_peak_rss_bytes=peaks["readback"], compiler_sha256=digest(compiler),
                  zstd_sha256=archive, replay_sha256=digest(replay))
    with (out / "report.json").open("x") as f:
        print(json.dumps(result, sort_keys=True, indent=2), file=f)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--zstd-lib", type=Path, required=True)
    parser.add_argument("--zstd-sha256")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--rotate", action="store_true")
    main(parser.parse_args())
