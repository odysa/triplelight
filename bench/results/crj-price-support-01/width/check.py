"""Verify the manifest and replay the three standalone reports offline."""

import contextlib
import hashlib
import io
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
REPORTS = ("upper", "profiles", "graphs")
DOCS = ("README.md", "UPPER.md", "GRAPHS.md", "EXACT.md",
        "RELATIVE.md", "ADDITIVE.md", "references.bib")


def verify_files():
    required = set(DOCS) | {"check.py"} | {
        name + suffix for name in REPORTS for suffix in (".py", ".json")
    }
    pending = required.copy()
    for line in (HERE / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        if name not in pending:
            raise ValueError(f"Unexpected or duplicate manifest entry {name!r}")
        actual = hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError(f"Checksum mismatch for {name}")
        pending.remove(name)
    if pending:
        raise ValueError(f"Missing manifest entries {sorted(pending)}")
    print(f"Verified {len(required)} files")


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    verify_files()
    for name in REPORTS:
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            runpy.run_path(str(HERE / (name + ".py")), run_name="__main__")
        if captured.getvalue().encode("utf-8") != (HERE / (name + ".json")).read_bytes():
            raise ValueError(f"Replay differs from {name}.json")
        print(f"Reproduced {name}.json")


if __name__ == "__main__":
    main()
