"""Restore only enrolled build inputs into a new directory outside a checkout."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
BASE = "1a9cd0b158a0b0382cad68015453cb54fe16a257"
BASE_TREE = "05532428a7784a589dce15c719c1dff4d002b24a"
STAGED_TREE = "b0c7652b516b9849fc7a10ed20bdb91364f18807"
DEPLOYMENT = "7f99aebb4ad2fb57e8e6a7f3e5b2f3efb3886f58a16c05e701364791986ff8d7"
BINDINGS = {
    "sources.sha256": "5e0df2530d7b9c0dcec6f5a319c66040d01f64d75a2777727b9191c0fc9cd8c4",
    "includes.sha256": "2dee29604e7d7fbc87195dbe5060e92f3bd0cb174abcebd9be5e5d7d52346727",
    "worker.patch": "800f28c0b0e7bc5d5d40f70ea605dc823e681da72775cbda7860ed399d6d2b1a",
}
ROOTS = ("src", "crates", "vendor/tiny_http", "bench/vldb/wdbench/src")
EXTRA = (
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
    "bench/vldb/wdbench/Cargo.toml",
    "bench/vldb/wdbench/Cargo.lock",
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def checked(name):
    raw = (HERE / name).read_bytes()
    require(digest(raw) == BINDINGS[name], "wrong " + name)
    return raw


def manifest(name):
    entries = {}
    for line in checked(name).decode("ascii").splitlines():
        value, path = line.split("  ", 1)
        require(
            re.fullmatch("[a-f0-9]{64}", value) and path not in entries,
            "bad digest or duplicate",
        )
        require(
            Path(path).as_posix() == path
            and not path.startswith("/")
            and ".." not in Path(path).parts,
            "relative names required",
        )
        entries[path] = value
    require(list(entries) == sorted(entries), "unsorted input inventory")
    return entries


def registration():
    sources = manifest("sources.sha256")
    aux = manifest("includes.sha256")
    require(
        len(sources) == 655 and len(aux) == 7 and not aux.keys() & sources.keys(),
        "roster",
    )
    public = json.loads((HERE / "deployment.json").read_bytes())
    require(
        "sources" not in public and public["tree"] == STAGED_TREE, "historical tree"
    )
    full = dict(public, sources=sources)
    raw = (json.dumps(full, sort_keys=True, separators=(",", ":")) + "\n").encode()
    require(digest(raw) == DEPLOYMENT, "historical deployment mismatch")
    delta = checked("worker.patch")
    touched = []
    for line in delta.decode().splitlines():
        if line.startswith("diff --git "):
            _, _, left, right = line.split()
            require(
                left.startswith("a/")
                and right.startswith("b/")
                and right[2:] in sources,
                "patch outside registered build",
            )
            touched.append(right[2:])
    require(len(touched) == len(set(touched)) == 67, "unexpected patch roster")
    return sources, aux, public


def verify(root):
    sources, aux, _ = registration()
    files = sources | aux
    have = set()
    for p in root.rglob("*"):
        require(not p.is_symlink(), "symlink in projected inputs")
        if p.is_dir():
            continue
        name = p.relative_to(root).as_posix()
        require(p.is_file() and name in files, f"unexpected {name}")
        require(digest(p.read_bytes()) == files[name], f"source drift in {name}")
        have.add(name)
    require(have == set(files), "incomplete input projection")


def check_run(path):
    """Fresh build and executable commitments may vary. The source map cannot."""
    sources, _, public = registration()
    raw = path.read_bytes()
    data = json.loads(raw)
    require(set(data) == set(public) | {"sources"}, "deployment schema")
    canonical = (
        json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    require(raw == canonical, "noncanonical deployment")
    require(
        data["tree"] == STAGED_TREE
        and data["sources"] == sources
        and data["witnesses"] == public["witnesses"],
        "wrong build inputs",
    )
    hashes = list(data["binaries"].values())
    require(
        data["binaries"].keys() == public["binaries"].keys()
        and len(set(hashes)) == 3
        and all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes + [data["build_log"]]),
        "binary pins",
    )
    print(digest(raw))


def extract(repo, target):
    """Read selected immutable blobs. No checkout, index, object writes or network."""
    _, aux, _ = registration()
    cmd = ["git", "--no-replace-objects", "-C", str(repo)]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_NO_LAZY_FETCH="1",
        GIT_OPTIONAL_LOCKS="0",
        GIT_ALLOW_PROTOCOL="",
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
    )

    def git(*args):
        return subprocess.check_output(cmd + list(args), env=env)

    require(
        Path(os.fsdecode(git("rev-parse", "--show-toplevel").strip())).resolve()
        == repo,
        "repository root required",
    )
    require(
        git("rev-parse", "--verify", BASE + "^{tree}").strip().decode() == BASE_TREE,
        "missing frozen public base",
    )
    require(
        not target.is_relative_to(repo) and not target.is_relative_to(HERE),
        "choose an external destination",
    )
    wanted = {}
    for line in git("ls-tree", "-rz", BASE, "--", *EXTRA, *ROOTS).split(b"\0"):
        if not line:
            continue
        fields, name = line.decode().split("\t")
        if (
            name not in EXTRA
            and name not in aux
            and not name.endswith((".rs", "/Cargo.toml"))
        ):
            continue
        mode, kind, oid = fields.split()
        require(mode == "100644" and kind == "blob", "only ordinary source blobs")
        wanted[name] = oid
    require(set(EXTRA) | set(aux) <= wanted.keys(), "missing build resources")
    target.mkdir(mode=0o700)
    req = "".join(oid + "\n" for oid in wanted.values()).encode("ascii")
    data = subprocess.check_output(cmd + ["cat-file", "--batch"], input=req, env=env)
    offset = 0
    for name, oid in wanted.items():
        end = data.index(b"\n", offset)
        key, kind, size = data[offset:end].decode().split()
        require(key == oid and kind == "blob", "wrong Git blob")
        offset = end + 1 + int(size)
        require(data[offset] == 10, "truncated Git blob")
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:
            f.write(data[end + 1 : offset])
        offset += 1
    require(offset == len(data), "trailing Git data")

    # No index is involved. Git applies the patch as ordinary files in a fresh tree.
    apply_env = {
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CEILING_DIRECTORIES": str(target.parent),
    }
    subprocess.run(
        [
            "git",
            "apply",
            "--no-index",
            "--unidiff-zero",
            "--whitespace=error-all",
            str(HERE / "worker.patch"),
        ],
        cwd=target,
        env=apply_env,
        check=True,
    )
    verify(target)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    cmd = p.add_subparsers(dest="command", required=True)
    cmd.add_parser("check").add_argument("--repo", type=Path)
    ex = cmd.add_parser("extract")
    ex.add_argument("repo", type=Path)
    ex.add_argument("target", type=Path)
    cmd.add_parser("verify").add_argument("target", type=Path)
    cmd.add_parser("check-run").add_argument("deployment", type=Path)
    a = p.parse_args()
    if a.command == "check-run":
        check_run(a.deployment)
        return
    if a.command == "check":
        registration()
        if a.repo is None:
            print(
                "Verified patch pin, 655-source receipt, 7 includes and the deployment commitment."
            )
            return
        with tempfile.TemporaryDirectory() as tmp:
            extract(a.repo.resolve(strict=True), Path(tmp).resolve() / "source")
    elif a.command == "extract":
        extract(a.repo.resolve(strict=True), a.target.resolve())
    else:
        verify(a.target.resolve(strict=True))
    print("Verified 655 registered build inputs and 7 additional include files.")


if __name__ == "__main__":
    main()
