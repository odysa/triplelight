"""Build the two historical TLRECT02 tools and standalone raw comparator offline."""

import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit


def commands(root, out):
    flags = ["rustc", "--edition=2024", "-Dwarnings", "-Copt-level=3", "-Ccodegen-units=1"]
    for rev in ("04", "10"):
        main = str(root / ("src" + rev) / "main.rs")
        target = str(out / ("rect" + rev))
        yield [*flags, main, "-o", target]
        yield [*flags, "--test", main, "-o", target + "-tests"]
        yield [target + "-tests", "--test-threads=1"]
    yield [*flags, str(root / "compare/compare.rs"), "-o", str(out / "compare")]
    yield [sys.executable, "-IBS", "-Werror", str(root / "compare/tests.py"), str(out / "compare")]


def build(root, out):
    manifests = kit.verify_sources(root)
    out.mkdir(mode=0o700)
    scratch = out / "tmp"
    scratch.mkdir()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("TL_", "TRIPLELIGHT_", "RUSTFLAGS", "RUSTC"))
    }
    env.update(RAYON_NUM_THREADS="1", LC_ALL="C", TMPDIR=str(scratch))
    rustc = subprocess.check_output(["rustc", "-vV"], env=env, cwd=out, text=True)
    kit.compiler(rustc)
    plan = dict(
        history=kit.HISTORY, rustc=rustc, manifests=manifests, commands=list(commands(root, out))
    )
    kit.save(out / "plan.json", plan)
    for i, cmd in enumerate(plan["commands"]):
        with (out / f"{i}.log").open("xb") as log:
            proc = subprocess.run(cmd, cwd=out, env=env, stdout=log, stderr=subprocess.STDOUT)
        kit.save(out / f"{i}.rc", proc.returncode)
        proc.check_returncode()
    kit.ensure(kit.verify_sources(root) == manifests, "changed source tree")
    binaries = {tool: kit.sha(out / tool) for tool in ("rect04", "rect10", "compare")}
    kit.save(
        out / "built.json",
        dict(history=kit.HISTORY, rustc=rustc, plan=kit.sha(out / "plan.json"), binaries=binaries),
    )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: compile.py RESTORED_HISTORY NEW_TOOLS_DIRECTORY")
    build(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve())
