"""Fresh Linux run. Only uses the pinned SPO projection and restored standalone sources."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract
import study
from study import require

OLD = "rbuild01/rect"
NEW = "tools13/release/rect"
CMP = "rbuild01/compare"
IMAGE = "layout01/1-2/index.bin"
PRIOR = "order01/report.json"
BOOT = Path("/proc/sys/kernel/random/boot_id")


def verify_sources(kit, tree, pins):
    kit.verify_sources(tree)
    folder = tree / "src13"
    manifest = folder / "SHA256SUMS"
    require(kit.sha(manifest) == pins["src13"], "wrong src13")
    for line in manifest.read_text("ascii").splitlines():
        h, name = line.split("  ")
        path = folder / name
        require(
            path.resolve().is_relative_to(folder) and not path.is_symlink() and kit.sha(path) == h,
            "src13 source",
        )


def prepare_drivers(kit, dst, pins):
    require(kit.HISTORY == pins["kit"], "wrong Linux kit")
    restored = kit.restore(dst)
    for tag in ("rank13", "sweep13"):
        name = tag + ".py"
        payload = (study.HERE / "historical" / (name + ".in")).read_bytes()
        require(study.digest(payload) == pins["receipts"][name], "driver hash")
        with (dst / name).open("xb") as f:
            f.write(payload)
    # The original sweep reads only six accepted reference output identities.
    # Mark this reconstructed lookup explicitly, never as a new validation.
    (dst / PRIOR).parent.mkdir()
    lookup = [
        dict(
            arm="dual-stars:auto",
            order=order,
            status="ok",
            output=dict(bytes=pins["source"]["bytes"], sha256=pins["orders"][order]),
        )
        for order in study.ORDERS
    ]
    kit.save(dst / PRIOR, dict(scope="prior output digests only", rows=lookup))
    return restored


def commands(tree, dst, source):
    flags = ["rustc", "--edition=2024", "-Dwarnings", "-Copt-level=3", "-Ccodegen-units=1"]
    for revision, name in (("src04", OLD), ("src13", NEW)):
        main = str(tree / revision / "main.rs")
        target = str(dst / name)
        yield [*flags, main, "-o", target]
        yield [*flags, "--test", main, "-o", target + "-tests"]
        yield [target + "-tests", "--test-threads=1"]
    yield [*flags, str(tree / "compare/compare.rs"), "-o", str(dst / CMP)]
    yield [sys.executable, "-IBS", "-Werror", str(tree / "compare/tests.py"), str(dst / CMP)]
    yield [str(dst / OLD), "build", "dual-stars", str(source), str(dst / IMAGE), "auto"]


def execute(command, dst, env, label):
    with (dst / (label + ".out")).open("xb") as out, (dst / (label + ".err")).open("xb") as err:
        status = subprocess.run(
            command, cwd=dst, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err
        ).returncode
    (dst / (label + ".rc")).write_text(str(status) + "\n")
    return status


def setup(kit, tree, source, dst, pins):
    require(kit.identity(source) == pins["source"], "wrong source")
    verify_sources(kit, tree, pins)
    restored = prepare_drivers(kit, dst, pins)
    for name in (OLD, NEW, IMAGE):
        (dst / name).parent.mkdir(parents=True)
    scratch = dst / "temp"
    scratch.mkdir()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("TL_", "TRIPLELIGHT_", "RUSTC", "RUSTFLAGS"))
    }
    env.update(LC_ALL="C", TMPDIR=str(scratch), RAYON_NUM_THREADS="1")
    rustc = subprocess.check_output(["rustc", "-vV"], text=True, cwd=dst, env=env)
    kit.compiler(rustc)
    steps = list(commands(tree, dst, source))
    kit.save(
        dst / "preparation.json", dict(commands=steps, drivers=restored, rustc=rustc, history=study.PIN)
    )
    for i, cmd in enumerate(steps):
        require(execute(cmd, dst, env, f"prep-{i}") == 0, "failed preparation step " + str(i))
    require(kit.identity(dst / IMAGE) == pins["image"], "reference build changed")
    verify_sources(kit, tree, pins)
    tools = extract.tools(pins)
    for key in (OLD, NEW, CMP, PRIOR):
        tools[key] = kit.sha(dst / key)
    require(all(kit.sha(dst / k) == v for k, v in tools.items()), "staged tools")
    kit.save(dst / "tools.json", tools)
    return tools


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, default=study.HERE.parent / "incidence-linux-kit-01")
    for field in ("history", "source", "out"):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    require(sys.platform == "linux", "Linux measurement required")
    sys.path.insert(0, str(args.kit.resolve(strict=True)))
    import kit

    tree = args.history.resolve(strict=True)
    source = args.source.resolve(strict=True)
    dst = args.out.resolve()
    dst.mkdir(mode=0o700)
    pins = study.anchors()
    tools = setup(kit, tree, source, dst, pins)
    env = dict(
        Z=str(dst),
        S=str(dst / "native/src"),
        I=str(source),
        PATH=os.environ["PATH"],
        boot=kit.sha(BOOT),
        SOURCE_HASH=pins["source"]["sha256"],
        TARGET_HASH=pins["image"]["sha256"],
    )
    status = {}
    for tag in ("rank13", "sweep13"):
        require(
            kit.sha(BOOT) == env["boot"] and all(kit.sha(dst / k) == v for k, v in tools.items()),
            "changed runtime",
        )
        status[tag] = execute(
            [sys.executable, "-IBS", "-Werror", str(dst / (tag + ".py"))], dst, env, tag
        )
        print(tag, status[tag], flush=True)
    kit.save(dst / "status.json", status)
    if any(status.values()):
        return 1
    require(kit.sha(BOOT) == env["boot"], "changed boot")
    audit = extract.Audit(lambda name: (dst / name).read_bytes(), pins, tools, os.sysconf("SC_PAGE_SIZE"))
    audit.project(dst / "data")
    study.write(dst / "derived", study.summarize(study.load(dst / "data/runs.csv")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
