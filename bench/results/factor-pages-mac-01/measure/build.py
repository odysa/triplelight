"""Build the server and two embedded workers from one clean local Git tree."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess

BINS = ["triplelight","wdbench-ids","wdbench-owned"]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def checked_tree(root, expected):
    def git(*args):
        return subprocess.check_output(["git","-C",root,*args]).strip()
    if not re.fullmatch("[a-f0-9]{40}", expected):
        raise ValueError("supply an independently recorded Git tree ID")
    if Path(os.fsdecode(git("rev-parse","--show-toplevel"))).resolve() != root:
        raise ValueError("use the checkout root")
    if git("diff-files","--name-only") or git("ls-files","--others","--exclude-standard"):
        raise ValueError("use a clean checkout or a fully staged patch")
    if git("write-tree").decode() != expected:
        raise ValueError("different source tree")


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("out",type=Path)
    cli.add_argument("--tree",required=True)
    a = cli.parse_args()
    source,out = a.source.resolve(strict=True),a.out.resolve()
    if out.is_relative_to(source):
        raise ValueError("use an output directory outside the checkout")
    checked_tree(source,a.tree)
    out.mkdir()
    (out/"tree").write_text(a.tree+"\n")
    env = dict(os.environ,CARGO_TARGET_DIR=str(out/"target"), CARGO_BUILD_JOBS="2", CARGO_INCREMENTAL="0")
    files = ["tree"]
    targets = {
        "server":["--features","server","--bin",BINS[0]],
        "workers":["--manifest-path","bench/vldb/wdbench/Cargo.toml","--features","owned",
                   "--bin",BINS[1],"--bin",BINS[2]],
    }
    for name,flags in targets.items():
        args = ["cargo","+1.100.0","build","--release","--locked","--offline",*flags]
        with (out/(name+".log")).open("xb") as log:
            result = subprocess.run(args,cwd=source,env=env,stdout=log,stderr=subprocess.STDOUT)
        (out/(name+".rc")).write_text(str(result.returncode)+"\n")
        result.check_returncode()
        files += [name+".rc",name+".log"]
    checked_tree(source,a.tree)
    files.extend("target/release/"+binary for binary in BINS)
    manifest = out/"SHA256SUMS"
    manifest.write_text("".join(f"{digest(out/name)}  {name}\n" for name in files))
    print("build_sha="+digest(manifest))


if __name__ == "__main__":
    main()
