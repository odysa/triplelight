"""Compile isolated consumers against the pinned, feature-free production adapter."""
import json
import os
from pathlib import Path
import subprocess
from typing import NamedTuple

from prepare import ADAPTER, HISTORY, TRIAL, VARIANTS, history, need, save, sha, validate

MANIFEST = TRIAL / "production/Cargo.toml"
LINK_INPUTS = frozenset((".rlib", ".rmeta", ".a", ".so", ".dylib"))
DEPS = ("rayon", "sha2", "triplelight_core", "triplelight_storage", "triplelight_rdf",
        "serde_json", "zstd")
CARGO = ["cargo", "build", "--release", "--offline", "--locked", "--lib"]
FLAGS = ["rustc", "--edition", "2024", "-C", "opt-level=3", "-C", "codegen-units=1",
         "-D", "warnings"]


def local(path, base, *, directory=False):
    if (not path.is_relative_to(base) or path.resolve(strict=True) != path
            or not (path.is_dir() if directory else path.is_file())):
        raise ValueError(f"unexpected Cargo path {path}")
    return path


class LinkPlan(NamedTuple):
    externs: dict[str, Path]
    searches: list[tuple[str, Path]]
    files: dict[str, str]

    def args(self):
        flags = []
        for kind, path in self.searches:
            flags.extend(["-L", f"{kind}={path}"])
        for name, path in self.externs.items():
            flags.extend(["--extern", f"{name}={path}"])
        return flags


def artifacts(root, phase):
    """Follow reported outputs, including libraries outside a shared deps directory."""
    release = phase / "target/release"
    externs = {"production": set(), "serde_json": set()}
    searches, files = set(), set()
    done = False
    with local(phase / "cargo.jsonl", phase).open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            reason = row["reason"]
            if done:
                raise ValueError("records after build-finished")
            if reason == "build-finished":
                if row["success"] is not True:
                    raise ValueError("unsuccessful Cargo build")
                done = True
            elif reason == "build-script-executed":
                for link in row["linked_paths"]:
                    kind, sep, path = link.partition("=")
                    if not sep:
                        kind, path = "all", link
                    if kind not in {"native", "all", "dependency", "crate", "framework"}:
                        raise ValueError("unknown link search kind")
                    searches.add((kind, local(Path(path), release, directory=True)))
            elif reason == "compiler-artifact":
                name = row["target"]["name"]
                if name in externs:
                    profile = row["profile"]
                    if (profile["opt_level"] != "3" or profile["test"] or profile["debug_assertions"]
                            or row["target"]["kind"] != ["lib"]):
                        raise ValueError("expected optimized lib artifacts")
                    if name == "production" and (
                            Path(row["manifest_path"]) != root / MANIFEST or row["features"]):
                        raise ValueError("wrong production manifest or features")
                for raw in row["filenames"]:
                    path = Path(raw)
                    if path.suffix in LINK_INPUTS:
                        files.add(local(path, release))
                        searches.add(("dependency", path.parent))
                        if name in externs and path.suffix == ".rlib":
                            externs[name].add(path)
    if not done or any(len(group) != 1 for group in externs.values()):
        raise ValueError("missing build-finished or missing/ambiguous external library")
    # Include hashed aliases of top-level libraries and native archives. Pin everything
    # rustc can select in these directories, even if Cargo didn't report the alias.
    for _, folder in searches:
        files.update(local(p, release) for p in folder.iterdir() if p.suffix in LINK_INPUTS)
    return LinkPlan({k: next(iter(v)) for k, v in externs.items()}, sorted(searches),
                    {str(p.relative_to(phase)): sha(p) for p in sorted(files)})


def dependencies(phase, plan):
    direct = {}
    for name in DEPS:
        found = [phase / path for path in plan.files
                 if Path(path).name.startswith(f"lib{name}-") and path.endswith(".rlib")]
        need(len(found) == 1, f"no unique dependency for {name}")
        direct[name] = found[0]
    return direct


def commands(phase, folder, plan):
    sequence = []
    externs = plan.externs
    if folder.name in ("rank", "adaptive"):
        direct = dependencies(phase, plan)
        library = LinkPlan(direct, plan.searches, plan.files)
        production = folder / "libproduction.rlib"
        # A separate crate identity prevents the patched adapter from
        # aliasing Cargo's unmodified production crate in the search path.
        sequence.append([*FLAGS, "--crate-type", "rlib", "--crate-name", "production",
                         "-C", "metadata=incidence_rank", *library.args(),
                         str(folder / "reader" / ADAPTER / "lib.rs"), "-o", str(production)])
        externs = {"production": production, "serde_json": direct["serde_json"]}
    app = LinkPlan(externs, plan.searches, plan.files)
    for target, extra in (("tests", ["--test"]), ("cycle", [])):
        sequence.append([*FLAGS, *app.args(), str(folder / "src/cycle.rs"), *extra,
                         "-o", str(folder / target)])
    return sequence


def compile_one(folder, env, sequence):
    save(folder / "commands.json", sequence)
    with (folder / "compile.log").open("xb") as log:
        for command in sequence:
            subprocess.run(command, cwd=folder, env=env, check=True,
                           stdout=log, stderr=subprocess.STDOUT)
    for tag, options in (("base", {}), ("packed", {"TL_PACKED_TAIL": "full",
                                                   "TL_PACKED_LAYOUT": "adaptive"})):
        scratch = folder / ("test-" + tag)
        scratch.mkdir()
        with (scratch / "tests.log").open("xb") as log:
            subprocess.run([str(folder / "tests"), "--test-threads=1"], cwd=folder, check=True,
                           env={**env, **options, "TMPDIR": str(scratch),
                                "TRIPLELIGHT_SCRATCH_DIR": str(scratch)},
                           stdout=log, stderr=subprocess.STDOUT)


def build(out):
    source = out / "source"
    restored = validate(out)
    need(restored == json.loads((out / "restored.json").read_bytes()), "source receipt changed")
    phase = out / "build"
    phase.mkdir(mode=0o700)
    tmp = phase / "tmp"
    tmp.mkdir()
    env = {k: v for k, v in os.environ.items()
           if k == "CARGO_HOME" or not k.startswith(("TL_", "TRIPLELIGHT_", "CARGO_",
                                                      "RUSTFLAGS", "RUSTC"))}
    env.update(CARGO_BUILD_JOBS="1", CARGO_INCREMENTAL="0", CARGO_NET_OFFLINE="true",
               RAYON_NUM_THREADS="1", LC_ALL="C", TMPDIR=str(tmp))
    rustc = subprocess.check_output(["rustc", "-vV"], env=env, cwd=out, text=True)
    cargo = subprocess.check_output(["cargo", "--version"], env=env, cwd=out, text=True)
    record = history()
    need(("commit-hash: " + record["rustc_commit"]) in rustc.splitlines()
         and ("release: " + record["toolchain"]) in rustc.splitlines()
         and cargo.split()[1] == record["toolchain"], "use the recorded Rust toolchain")
    command = [*CARGO, "--manifest-path", str(source / MANIFEST), "--target-dir",
               str(phase / "target"), "--message-format=json-render-diagnostics"]
    save(phase / "recipe.json", dict(command=command, cargo=cargo, rustc=rustc))
    with (phase / "cargo.jsonl").open("xb") as log, (phase / "cargo.err").open("xb") as err:
        subprocess.run(command, cwd=source, check=True, env=env, stdout=log, stderr=err)
    plan = artifacts(source, phase)
    save(phase / "libraries.json", plan.files)
    receipts = {}
    for variant in VARIANTS:
        folder = out / variant
        compile_one(folder, env, commands(phase, folder, plan))
        receipts[variant] = dict(variant=variant, history=HISTORY, rustc=rustc, cargo=cargo,
                                 consumer=restored["consumers"][variant], resources=record["resources"],
                                 libraries=sha(phase / "libraries.json"), binary=sha(folder / "cycle"))
    need(plan == artifacts(source, phase) and restored == validate(out), "build input changed")
    for variant, receipt in receipts.items():
        save(out / variant / "built.json", receipt)
        print(variant, receipt["binary"])
