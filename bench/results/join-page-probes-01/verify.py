"""Check the complete inventory, then rebuild each result without writing files."""

import difflib
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "SHA256SUMS"


def verify_inventory():
    entries = {}
    for line in MANIFEST.read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        if name in entries:
            raise SystemExit(f"duplicate digest entry for {name}")
        entries[name] = digest
    contents = {
        path.relative_to(ROOT).as_posix(): path
        for path in ROOT.rglob("*")
        if path.is_file() and path != MANIFEST and "__pycache__" not in path.parts
    }
    if set(entries) != set(contents):
        raise SystemExit(f"inventory mismatch {sorted(set(entries) ^ set(contents))}")
    for name, path in contents.items():
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != entries[name]:
            raise SystemExit(f"checksum mismatch for {name}")
    print(f"{len(entries)} files passed SHA-256", flush=True)


def verify_result(script, result):
    # The child isolates third-party and user packages while still allowing
    # standard imports of neighboring scripts.
    run = subprocess.run(
        [sys.executable, "-E", "-s", "-B", "-S", f"scripts/{script}.py"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        check=True,
    )
    expected = (ROOT / "expected" / f"{result}.json").read_bytes()
    if expected != run.stdout:
        diff = difflib.unified_diff(
            expected.decode().splitlines(),
            run.stdout.decode().splitlines(),
            fromfile=f"expected/{result}.json",
            tofile=f"replay of {script}.py",
            lineterm="",
        )
        raise SystemExit("\n".join(diff))
    print(f"{script} passed", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Python assertions must be enabled")
    print(f"Python {sys.version.split()[0]}", flush=True)
    verify_inventory()
    for task in (
        "oracle",
        "bounds",
        "mean",
        "discount",
        "layers",
        "compact",
        "check",
        "selfjoin",
        "tables",
        "audit",
        "controls",
    ):
        verify_result(task, "result" if task == "audit" else task)
    subprocess.run(
        [sys.executable, "-E", "-s", "-B", "-S", "scripts/history.py"],
        cwd=ROOT,
        check=True,
    )
