"""Verify local pins and reproduce every proof report in an isolated interpreter."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
TESTS = (
    ("check.py", "report.json"),
    ("bridge.py", "bridge.json"),
    ("independent.py", "independent.json"),
    ("audit.py", "audit.json"),
)


def check_manifest(name):
    entries = (HERE / name).read_text(encoding="utf-8").splitlines()
    if not entries:
        raise ValueError(f"empty manifest {name}")
    seen = set()
    for entry in entries:
        digest, path = entry.split("  ", 1)
        if path in seen or sha256((HERE / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"duplicate or changed input {path}")
        seen.add(path)


def main():
    for name in ("SHA256SUMS", "SOURCES"):
        check_manifest(name)
    for program, report in TESTS:
        result = subprocess.run(
            [sys.executable, "-IBS", "-Werror", program], cwd=HERE, check=True, stdout=subprocess.PIPE
        )
        if result.stdout != (HERE / report).read_bytes():
            raise ValueError(f"{program} differs from {report}")
        print(f"{report} reproduced", flush=True)


if __name__ == "__main__":
    main()
