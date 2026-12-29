"""Reconcile all projected enumeration attempts and replay bounded cut checks."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
HISTORY = ROOT / "history"
GAME = (ROOT.parents[1] / "crj-price-game-01").resolve()
SOURCE = GAME.parents[2]


def require(condition, what):
    if not condition:
        raise ValueError(what)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inventory(folder, path):
    names = set()
    for record in path.read_text().splitlines():
        pin, name = record.split("  ")
        f = folder / name
        require(f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(folder), name)
        require(name not in names and sha(f.read_bytes()) == pin, name)
        names.add(name)
    return names


def validate(records):
    require(len(records) == 4, "incomplete attempts")
    prefix = (ROOT / "prefix.jsonl").read_bytes()
    final = (ROOT / "faces.jsonl").read_bytes()
    require(len(prefix.splitlines()) == 16 and len(final.splitlines()) == 20, "journal lengths")
    require((ROOT / "PLAN.md").is_file(), "no acquisition plan")
    require(len(inventory(SOURCE, ROOT / "SOURCES")) > 25, "source coverage")
    previous = b""
    for number, (entry, status) in enumerate(zip(records, (1, 124, 1, 0), strict=True), 1):
        require(entry["attempt"] == number and entry["status"] == status, "attempt")
        require(entry["limit_s"] == (1200 if number < 3 else 3600), "deadline")
        require(entry["native"] is (number >= 3), "external flow proposer")
        folder = HISTORY / str(number) if number < 4 else ROOT
        journal = prefix if number < 4 else final
        require(sha(journal) == entry["journal"] and len(journal.splitlines()) == entry["records"],
                "attempt output")
        error = folder / "exception.txt"
        require(error.is_file() == (status == 1), "exception presence")
        trace = error.read_bytes() if error.exists() else b""
        require(sha(trace) == entry["error"], "exception digest")
        if trace:
            require(trace.endswith(b"ValueError: too many free classes\n"), "different stop")
        trial = folder / "TRIAL"
        require(sha(trial.read_bytes()) == entry["registration"], "source registration")
        names = inventory(folder, trial)
        base = {"PLAN.md", "resolve.py", "check.py", "residual.py", "check.json"}
        require(names == (base | {"moves.py"} if number == 4 else base), "registered files")
        plan = (folder / "PLAN.md").read_bytes()
        require(plan.startswith(previous) and len(plan) > len(previous), "registration history")
        previous = plan.rstrip()
        # Use the Python solver for the bounded checks, independently of the recorded executable.
        env = {k: v for k, v in os.environ.items() if k != "TL_PRICE_PROPOSAL"}
        actual = subprocess.check_output(
            [sys.executable, "-IBS", "-Werror", "check.py", str(GAME)], cwd=folder, env=env
        )
        require(actual == (folder / "check.json").read_bytes(), "bounded controls")
    require(records[0]["journal"] == records[1]["journal"] == records[2]["journal"], "prefix")


if __name__ == "__main__":
    data = (HISTORY / "runs.json").read_bytes()
    require(sha(data) == "0fce5b2090896fe306aa7a7bcd2ba85054691589b56db93fbd3066a765160f3e", "attempt record")
    validate(json.loads(data))
    print("Four registered methods. Three partial enumerations and twenty paid-lattice records.")
