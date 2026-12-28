"""Portable integrity and deterministic-output checks for the proof models."""
from contextlib import redirect_stdout
import hashlib
import io
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent
FILES = {"README.md", "separation.md", "check.py", "expected.json",
         "check.js", "guarded.py", "guarded.expected.json", "verify.py"}


def manifest():
    entries = []
    for name in sorted(FILES):
        path = ROOT / name
        if not path.is_file() or path.is_symlink():
            raise SystemExit("Missing regular file " + name)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        entries.append(f"{digest}  {name}\n")
    pin = ROOT / "SHA256SUMS"
    if pin.is_symlink() or "".join(entries) != pin.read_text(encoding="ascii"):
        raise SystemExit("SHA256SUMS mismatch")


def compare(actual, name):
    if actual != (ROOT / name).read_text(encoding="ascii"):
        raise SystemExit("Output mismatch against " + name)


def main():
    manifest()
    if sys.argv[1:] == ["--javascript"]:
        compare(sys.stdin.read(), "guarded.expected.json")
        print("JavaScript guard checks passed.")
        return
    if sys.argv[1:]:
        raise SystemExit("Usage: verify.py [--javascript]")
    for script, expected in [("check.py", "expected.json"), ("guarded.py", "guarded.expected.json")]:
        output = io.StringIO()
        with redirect_stdout(output):
            runpy.run_path(str(ROOT / script), run_name="__main__")
        compare(output.getvalue(), expected)
    print("Both event and guard checks passed.")


if __name__ == "__main__":
    main()
