"""Serial build, paired miniature and optional authenticated full acquisition."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release
from release import require

PRIMARY = "python3.12"
REPLAY = "python3.14"
KIT = release.ARCHIVES["study"]


def python(interpreter, script, *args):
    return [interpreter, "-IBS", "-Werror", script, *args]


def checksum(path):
    require(path.is_file() and not path.is_symlink(), "not a regular file")
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Experiment:
    def __init__(self, work, new):
        release.canonical_external(work)
        self.work = work
        self.src = work/"sources"
        self.log = work/"logs"
        self.study = self.src/"study"/"study.py"
        files = release.package()
        if new:
            work.mkdir(mode=0o700)
            self.log.mkdir(mode=0o700)
            release.restore(self.src, files)
        else:
            require(self.log.is_dir() and not self.log.is_symlink(), "missing logs")
            release.verify(self.src, files)

    def capture(self, tag, command, cwd=None):
        target = self.log/(tag+".stdout")
        with target.open("xb") as out, (self.log/(tag+".stderr")).open("xb") as err:
            subprocess.run(command, cwd=cwd or self.work, stdin=subprocess.DEVNULL,
                           stdout=out, stderr=err, check=True)
        return target.read_bytes()

    def acquire(self, label, mode, *args, py=PRIMARY):
        return self.capture(label, python(py, self.study, mode, KIT, *args))

    def build(self):
        version = self.capture("compiler", ["rustc", "+1.100.0", "-vV"])
        require(version.startswith(b"rustc 1.100.0 "), "wrong compiler")
        a, b = self.src/"oracle", self.src/"census"
        self.acquire("validate-sources", "sources", a, b/"src")
        require(self.acquire("checks", "check") == self.acquire("checks-replay", "check", py=REPLAY),
                "inconsistent synthetic checks")
        for label in ("fixture", "layouts"):
            self.capture(label, python(PRIMARY, release.ROOT/"smoke.py", label))
        meta = self.capture("generate", python(PRIMARY, a/"fixture.py", "write", self.work/"fixture"))
        require(meta == release.read(a/"expected.json"), "synthetic manifest")
        for folder, source, name in ((a, "support.rs", "oracle"), (b/"src", "main.rs", "candidate")):
            self.capture("build-"+name, [
                "rustc", "+1.100.0", "--edition", "2024", "-Dwarnings", "-Coverflow-checks=yes",
                "-Ccodegen-units=1", "-O", source, "-o", self.work/name,
            ], cwd=folder)
        release.verify(self.src, release.package())

    def collect(self, stage, *args):
        require(stage in ("mini", "real"), "unknown stage")
        oracle = self.work/"oracle"
        candidate = self.work/"candidate"
        folder = self.work/stage
        raw = self.acquire(stage, stage, oracle, checksum(oracle), candidate, checksum(candidate),
                           *args, folder)
        result = json.loads(raw)
        require(result["stage"] == stage and result["verified"] == 6
                and result["rejected"] == (8 if stage == "mini" else 0), "incomplete acquisition")
        seal = result["evidence"]
        require(self.acquire(stage+"-replay", "replay", folder, seal, py=REPLAY) == raw,
                "cross-version replay")
        if stage == "mini":
            # The census decoder is deliberately limited to the miniature.
            self.capture("layout-crosscheck", [
                PRIMARY, "-IBS", "-Werror", "-c",
                'import sys,runpy;sys.path.insert(0,".");runpy.run_path("audit.py",run_name="__main__")',
                folder/"dual.bin", folder/"coarse-dual.stderr",
            ], cwd=self.src/"census")
        release.verify(self.src, release.package())
        print(seal)


def main():
    os.umask(0o077)
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "mini":
        trial = Experiment(Path(args[1]), new=True)
        trial.build()
        trial.collect("mini", trial.work/"fixture")
    elif len(args) == 5 and args[0] == "real":
        trial = Experiment(Path(args[1]), new=False)
        pin = args[2]
        # The historical collector replays this exact pilot and checks
        # that the two executables match before mapping either real image.
        trial.collect("real", Path(args[3]), Path(args[4]), trial.work/"mini", pin)
    else:
        sys.exit("usage: driver.py mini FRESH_DIR | real WORK MINI_SHA GRAPH_SEG IMAGE_COARSE")


if __name__ == "__main__":
    main()
