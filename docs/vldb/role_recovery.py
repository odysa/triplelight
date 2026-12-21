"""Recover both generations of evidence in temporary trees and recheck every slot."""

import argparse
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import role_archive as base
from . import role_hold, role_retire_native
from .role_costs import require

SOURCES = {
    "hold": base.SOURCES["v2"],
    "gr": "1898c607a1d8c071f74f7e608e65b0dea8234b82",
}
ARCHIVE = base.ROOT / "recovery.json.gz"


def capture(root):
    rows = {}
    for code, directory, exe, pattern in (
        ("gr", "gr-receipts", "gr-receipts", "*/*/plan.json"),
        ("hold", "g6-hold", "g6-receipts", "*/plan.json"),
    ):
        path = root / directory
        require((path / "source").read_text().strip() == SOURCES[code], "wrong source")
        binary = (root / exe / "launch").read_bytes()
        for plan in sorted(path.glob(pattern)):
            key = plan.parent.relative_to(path).as_posix()
            rows[key if code == "gr" else f"hold/{key}"] = base.capture_panel(
                plan, binary
            )
    return dict(sources=SOURCES, panels=rows)


def check(name, panel):
    policy, label = name.split("/")
    require(
        policy in {"hold", "one", "retire", "defer", "both"}
        and all(part.isalnum() for part in label.split("-")),
        "unsafe or unknown campaign",
    )
    plan = json.loads(panel["plan"])
    extra = {}
    if policy in {"one", "retire", "both"}:
        extra["retire"] = True
    if policy in {"defer", "both"}:
        extra["defer"] = True
    base.check_plan(plan, "v2", extra=extra)
    require(plan["flags"]["positions"] is True, "must resume")


def verify(ledger):
    require(ledger["sources"] == SOURCES, "unknown generation")
    retired = json.loads((base.ROOT / "retirement.json").read_bytes())
    held = json.loads((base.ROOT / "held-early.json").read_bytes())
    expected = set(retired["campaigns"]) | {f"hold/{k}" for k in held["campaigns"]}
    require(set(ledger["panels"]) == expected, "missing or additional campaign")
    with TemporaryDirectory() as folder:
        root = Path(folder)
        base.unpack(json.loads(gzip.decompress(base.ARCHIVE.read_bytes())), root)
        for name, panel in ledger["panels"].items():
            check(name, panel)
            base.restore(root / name, panel)
        require(role_retire_native.audit(root, root) == retired, "different GR results")
        require(role_hold.audit(root / "hold") == held, "different Early controls")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, help="root with both original receipts")
    args = parser.parse_args()
    if args.capture:
        raw = capture(args.capture)
        verify(raw)
        with ARCHIVE.open("xb") as out:
            out.write(
                gzip.compress(
                    json.dumps(raw, separators=(",", ":"), sort_keys=True).encode(),
                    mtime=0,
                )
            )
    data = json.loads(gzip.decompress(ARCHIVE.read_bytes()))
    verify(data)
    print("Replayed", sum(len(v["attempts"]) for v in data["panels"].values()),
          "recovery and later control attempts.")
