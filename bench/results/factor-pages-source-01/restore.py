"""Reconstruct a measured TripleLight build from local upstream Git objects."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
INDEX = "820efa3d54783769972f458c8bd18ed9ffafd8258386dcde0b672d64436afcf6"
STAGES = ("mac-stock", "base", "candidate", "profile", "duo", "safe725")
INPUTS = ("Cargo.lock", "Cargo.toml", "LICENSE", "README.md", "rust-toolchain.toml",
          "bench/vldb/wdbench", "crates", "examples", "src", "vendor")


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def pinned(path, expected):
    need(path.is_file() and not path.is_symlink(), f"not a regular file: {path.name}")
    raw = path.read_bytes()
    need(digest(raw) == expected, f"unexpected digest: {path.name}")
    return raw


def catalog():
    result = json.loads(pinned(HERE / "sources.json", INDEX))
    need(result["versions"].keys() == set(STAGES), "source stages")
    for name in STAGES[2:]:
        patch(name, result["versions"])
    return result


def patch(name, versions):
    meta = versions[name]["patch"]
    return pinned(HERE / "patches" / (name + ".diff"), meta["sha256"])


def git(folder, *args, data=b""):
    # A caller's Git environment must not redirect our temporary index.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(LC_ALL="C", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
               GIT_ALLOW_PROTOCOL="", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.check_output(["git", "--no-replace-objects", "-C", folder, *args],
                                   input=data, env=env)


def stage(folder, repo, parent, changes, expected):
    # Read published objects from a local checkout. All index operations
    # and new blobs go to a fresh private repository.
    path = git(repo, "rev-parse", "--path-format=absolute", "--git-path", "objects").rstrip(b"\n")
    need(path.startswith(b"/") and b"\n" not in path, "invalid local object path")
    git(folder, "init", "--quiet", "--initial-branch=replay", "--template=")
    (folder / ".git/objects/info/alternates").write_bytes(path + b"\n")
    commit = parent["commit"]
    need(git(folder, "cat-file", "-t", commit) == b"commit\n", "missing upstream commit")
    need(git(folder, "rev-parse", commit + "^{tree}").strip().decode() == parent["tree"],
         "upstream tree")
    git(folder, "update-ref", "HEAD", commit)
    git(folder, "read-tree", commit)
    for delta in changes:
        git(folder, "apply", "--cached", "--unidiff-zero", "--whitespace=error-all", "-",
            data=delta)
    need(git(folder, "write-tree").decode().strip() == expected, "whole Git tree differs")


def materialize(folder):
    # The ten source roots are the original Linux build export. Other
    # tracked files remain in the index for full-tree identity checks.
    names = git(folder, "ls-files", "-z", "--", *INPUTS).split(b"\0")[:-1]
    others = sorted(set(git(folder, "ls-files", "-z").split(b"\0")[:-1]) - set(names))
    git(folder, "update-index", "--skip-worktree", "-z", "--stdin",
        data=b"".join(v + b"\0" for v in others))
    git(folder, "checkout-index", "--index", "-z", "--stdin",
        data=b"".join(v + b"\0" for v in names))
    need(not git(folder, "diff-files", "--name-only"), "unstaged changes")
    return [p.decode("ascii") for p in names]


def manifest(folder, names, spec):
    need(len(names) == spec["files"] and sorted(set(names)) == names, "export inventory")
    lines = []
    for name in names:
        file = folder / name
        need(file.is_file() and not file.is_symlink(), "non-file in export")
        lines.append(f"{digest(file.read_bytes())}  {name}\n")
    raw = "".join(lines).encode("ascii")
    need(digest(raw) == spec["manifest"], "build input manifest differs")
    return raw


def receipts(name, spec, parent, raw):
    # The original base revision is a commit. The candidate revisions are
    # Git trees. No Linux registration was made for the macOS stock commit.
    if name == "mac-stock":
        return {"mac-stock-tree": raw}
    key = parent["commit"] if name == "base" else spec["tree"]
    parts = {name + "-tree": raw, name + "-revision": (key + "\n").encode("ascii")}
    seal = "".join(f"{digest(data)}  {path}\n" for path, data in parts.items()).encode("ascii")
    need(digest(seal) == spec["seal"], "export seal differs")
    return {**parts, name + "-seal": seal}


def restore(repo, name, out, staged=False):
    source = catalog()
    versions = source["versions"]
    spec = versions[name]
    parent = source["parents"][spec["parent"]]
    need(not out.is_symlink() and not out.resolve().is_relative_to(HERE), "use an external output")
    out.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=out) as work:
        folder = Path(work) / "src"
        folder.mkdir()
        stage(folder, repo, parent, (patch(p, versions) for p in spec["patches"]), spec["tree"])
        raw = manifest(folder, materialize(folder), spec)
        for file, data in receipts(name, spec, parent, raw).items():
            (out / file).write_bytes(data)
        if not staged:
            (folder / ".git").rename(Path(work) / "index")
        folder.rename(out / "src")
    print(name, spec["tree"], spec["files"], spec["manifest"])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("repo", type=Path, help="local TripleLight Git history")
    parser.add_argument("version", choices=(*STAGES, "verify"))
    parser.add_argument("destination", type=Path, nargs="?", help="fresh directory for one export")
    parser.add_argument("--staged", action="store_true", help="retain the private Git index")
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    if args.version == "verify":
        if args.destination is not None or args.staged:
            parser.error("verify uses temporary outputs")
        for name in STAGES:
            with tempfile.TemporaryDirectory() as work:
                restore(repo, name, Path(work) / "build")
    elif args.destination is None:
        parser.error("a fresh destination is required")
    else:
        restore(repo, args.version, args.destination, args.staged)


if __name__ == "__main__":
    main()
