"""Offline replay of the archived local benchmark runs."""

from pathlib import Path
from hashlib import sha256
import csv
import subprocess
import sys

if not __debug__:
    raise RuntimeError("assertions required")
for line in Path("SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ")
    assert sha256(Path(name).read_bytes()).hexdigest() == digest, name

base = Path("../embedded-directed-overlap-01").resolve()


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


controls = {
    r["key"]: r for r in read(base / "transfer/relaxed.tsv") if r["arm"] == "directed"
}
counts = read(base / "transfer/counts.tsv")
assert len(counts) == len(controls) == 8
for r in counts:
    assert controls[r["key"]]["rows"] == r["rows"]
for folder in (Path("pilots"), Path("pilots/bands")):
    for run, n in (("pilot", 4), ("warm", 3)):
        data = read(folder / (run + ".tsv"))
        assert len(data) == n
        for r in data:
            assert r["key"] == counts[0]["key"]
            assert r["state"] in ("ok", "timeout")
            if r["state"] == "ok":
                assert all(
                    r[k] == controls[r["key"]][k] for k in ("rows", "sha256", "bag")
                )
            else:
                assert run == "pilot" and int(r["rows"]) <= int(counts[0]["rows"])
for name in ("panel", "split", "actual", "cap"):
    script = "../timed.py" if name in ("panel", "split") else "verify.py"
    result = subprocess.check_output(
        [sys.executable, "-B", "-W", "error", script, str(base)], cwd=name
    )
    assert result == Path(name, "report.txt").read_bytes(), name
    print(name, "ok")
