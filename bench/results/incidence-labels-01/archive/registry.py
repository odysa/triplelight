"""Pinned source and schedule. No path or sample ordinal reaches a query reader."""

import json
from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
MATRIX = HERE.parent / "accessmatrix1087"
MATRIX_SHA = "d6991f9929974c7b999abc0348fbe2cb1163d6b341a13b91b06239c496fc8fdb"
ORIGINAL = "440523bad3a7cab2fc3a26f5c468ecd369014d6cc16a128e76b5003ff378ed85"
MINIATURE = "2f1b72117022ba3c3dfca96c5cb87754fb32ec5be376d7503c75cf54aab1bd49"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(raw):
    return sha256(raw).hexdigest()


def package(root, fixed=None):
    text = (root / "SHA256SUMS").read_bytes()
    require(fixed is None or digest(text) == fixed, "wrong package")
    for line in text.decode().splitlines():
        pin, name = line.split("  ")
        item = root / name
        require(not item.is_symlink() and item.resolve().is_relative_to(root), "pin path")
        require(digest(item.read_bytes()) == pin, "package changed " + name)
    return digest(text)


def trusted_modules():
    package(MATRIX, MATRIX_SHA)
    sys.path.insert(0, str(MATRIX))
    import study
    import schedule
    import report
    import probes

    return study, schedule, report, probes


study, schedule, report, probes = trusted_modules()
access, wire = schedule.readers()
require(study.package() == MATRIX_SHA, "wrong matrix")
compact = report.compact


def population(tiny):
    rows = schedule.plans(
        MATRIX / "mini.tsv" if tiny else schedule.COARSE / "plan.tsv",
        schedule.MINI_PLAN if tiny else schedule.PLAN,
    )
    require(all(i == r["i"] for i, r in enumerate(rows)), "population order")
    return rows


def reference(tiny, root):
    pin = MINIATURE if tiny else ORIGINAL
    status, seal = study.audit(SimpleNamespace(out=root, pin=pin))
    require(status["passed"] and seal == pin, "invalid control")
    source = json.loads((root / "registration.json").read_bytes())
    require(source["tiny"] == tiny, "scope")
    rows = schedule.population(tiny)
    ledger = [json.loads(line) for line in (root / "ledger.jsonl").read_bytes().splitlines()]
    require(len(rows) == len(ledger), "frames")
    return source["inputs"], list(zip(rows, ledger, strict=True))
