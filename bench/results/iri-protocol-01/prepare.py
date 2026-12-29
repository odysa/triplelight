"""Operator-only local preparation. All outputs are new and private."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "kit"))
from enrolled import REF, GRAPH, release
import protocol as p
import pins

OVERLAY = HERE.parent / "iri-lanes-01" / "second.diff"


def inventory(folder):
    files = []
    for entry in folder.rglob("*"):
        p.check(not entry.is_symlink(), "symlink")
        name = entry.relative_to(folder).as_posix()
        if not entry.is_dir() and name != "SHA256SUMS":
            p.check(entry.is_file(), "unexpected entry")
            files.append(f"{p.file_hash(entry)}  {name}\n")
    return "".join(sorted(files, key=lambda row: row[66:])).encode()


def original():
    for path in (p.HERE, HERE):
        p.check(inventory(path) == (path / "SHA256SUMS").read_bytes(), "changed distribution")
    pins.seal(p.file_hash(p.HERE / "SHA256SUMS"))


def source(src, role):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=src).decode().strip()
    spec = REF["sources"][role]
    p.check(git("rev-parse", "HEAD") == spec["commit"]
            and git("write-tree") == spec["tree"], "source revision")
    git("diff", "--quiet", "--")
    p.check(not git("ls-files", "--others", "--exclude-standard"), "untracked source")


def build(work, repo, role):
    spec = REF["sources"][role]
    root = work / role
    root.mkdir()
    src = root / "src"
    subprocess.run(["git", "clone", "--local", "--no-hardlinks", "--no-checkout",
                    str(repo.resolve(strict=True)), str(src)], check=True)
    subprocess.run(["git", "checkout", "--detach", spec["commit"]], cwd=src, check=True)
    if role == "candidate":
        p.check(p.file_hash(OVERLAY) == spec["overlay"], "wrong overlay")
        subprocess.run(["git", "apply", "--index", str(OVERLAY)], cwd=src, check=True)
    source(src, role)
    env = dict(os.environ, CARGO_TARGET_DIR=str(root / "target"), CARGO_INCREMENTAL="0",
               CARGO_BUILD_JOBS="2", CARGO_NET_OFFLINE="true")
    args = ["cargo", "+1.100.0", "build", "--locked", "--offline", "--release"]
    for cmd, flags in (("server", ["--features", "server", "--bin", "triplelight"]),
                       ("workers", ["--manifest-path", "bench/vldb/wdbench/Cargo.toml",
                                    "--features", "owned", "--bin", "wdbench-ids",
                                    "--bin", "wdbench-owned"])):
        with (root / (cmd + ".log")).open("xb") as log:
            proc = subprocess.run(args + flags, cwd=src, env=env, stdout=log, stderr=log)
        (root / (cmd + ".rc")).write_text(f"{proc.returncode}\n")
        proc.check_returncode()
    source(src, role)
    p.save(root / "source.json", spec)
    (root / "tree").write_text(spec["tree"] + "\n")
    hashes = {k: p.file_hash(root / "target/release" / v) for k, v in pins.PROGRAM.items()}
    (root / "SHA256SUMS").write_text(release(role, hashes))
    print(p.file_hash(root / "SHA256SUMS"))


def generator(work):
    code = work / "stock/src/bench/vldb"
    p.check(p.file_hash(code / "workload.py") == GRAPH["generator"], "generator drift")
    out = work / "bi11.nt"
    p.check(not out.exists() and not out.is_symlink(), "refuse overwrite")
    sys.path.insert(0, str(code))
    import workload
    workload.gen_bsbm(str(out), scale=GRAPH["scale"])
    p.check(out.stat().st_size == GRAPH["nt_bytes"] and p.file_hash(out) == GRAPH["nt_sha256"],
            "wrong N-Triples stream")


def full_image(base, expected):
    p.check(base.is_dir() and not base.is_symlink() and
            {i.name for i in base.iterdir()} == set(expected), "snapshot roster")

    def inspect():
        stamps = {}
        for key, entry in expected.items():
            path = base / key
            p.check(path.is_file() and not path.is_symlink(), "invalid index")
            stamps[key] = pins.stamp(path)
            p.check(stamps[key][2] == entry["bytes"], "size mismatch")
        return stamps

    before = inspect()
    for key, entry in expected.items():
        p.check(p.file_hash(base / key) == entry["sha"], "index content drift " + key)
    p.check(before == inspect(), "snapshot changed during enrollment")
    return before


def receipt(root, role):
    source(root / "src", role)
    path = root / "SHA256SUMS"
    info = pins.enrollment(dict(release=str(root / "target/release"),
                                manifest=str(path), pin=p.file_hash(path)))
    p.check(info["entries"] == release(role, pins.expected_hashes(info)), "wrong build receipt")
    for line in info["entries"].splitlines():
        digest, name = line.split("  ", 1)
        if not name.startswith("target/"):
            p.check(p.file_hash(root / name) == digest, "source receipt drift")
    return info["pin"]


def image(work):
    base = work / "base"
    releases = {role: receipt(work / role, role) for role in REF["sources"]}
    stamps = full_image(base, GRAPH["files"])
    snap = dict(enrollment="bi11-full-image-v1", stamps=stamps, files=GRAPH["files"],
                manifest=REF["manifest"], sample_sha256=REF["sample_sha256"], releases=releases)
    pins.check_snapshot(base, snap)
    return p.wire(snap)


def render(raw):
    template = (p.HERE / "pins.py").read_text()
    p.check(template.count(pins.BASE_PIN) == 1, "unexpected pin layout")
    return template.replace(pins.BASE_PIN, p.sha(raw)).encode()


def check_driver(work, full=False):
    target = work / "driver"
    p.check(target.resolve(strict=True) == target, "aliased driver")
    raw = (target / "base.json").read_bytes()
    if full:
        p.check(raw == image(work), "snapshot or build changed")
    rendered = {"base.json": raw, "pins.py": render(raw)}
    expected = []
    for row in (p.HERE / "SHA256SUMS").read_text().splitlines():
        digest, path = row.split("  ", 1)
        if path in rendered:
            digest = p.sha(rendered[path])
        expected.append(f"{digest}  {path}\n")
    data = "".join(expected).encode()
    p.check(data == inventory(target) == (target / "SHA256SUMS").read_bytes(),
            "bound driver differs from the template")
    return p.sha(data)


def bind(work):
    raw = image(work)
    target = work / "driver"
    shutil.copytree(p.HERE, target)
    (target / "base.json").write_bytes(raw)
    (target / "pins.py").write_bytes(render(raw))
    (target / "SHA256SUMS").write_bytes(inventory(target))
    print(check_driver(work))


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    cmds = ap.add_subparsers(dest="operation", required=True)
    cmd = cmds.add_parser("build")
    cmd.add_argument("role", choices=REF["sources"])
    cmd.add_argument("repo", type=Path)
    cmds.add_parser("generate")
    cmds.add_parser("bind")
    cmds.add_parser("recheck")
    args = ap.parse_args()
    work = args.work.resolve(strict=True)
    p.check(work.is_dir() and not work.is_relative_to(HERE), "separate work directory required")
    original()
    if args.operation == "build":
        build(work, args.repo, args.role)
    elif args.operation == "generate":
        generator(work)
    elif args.operation == "recheck":
        print(check_driver(work, full=True))
    else:
        bind(work)


if __name__ == "__main__":
    main()
