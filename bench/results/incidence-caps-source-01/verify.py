"""Verify the bounded collector and reproduce its public experimental design offline."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore

DEPLOYMENT = "7f99aebb4ad2fb57e8e6a7f3e5b2f3efb3886f58a16c05e701364791986ff8d7"
DESIGN = "ed4d9d799ae3b1f49d4f59ffdd0fa9a384c43ed22166d783a52f96d285f604c5"
PLAN = "5ff1a156a8b073605a59d025d04b40af6650681e37437c43b37dab2b887ef94d"
FINAL = "b68678baf883ee11a5552ad5a9b16e1b07f3ec4507144f8a793a4af6582b0a35"
SEG = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
PRLIMIT = "126ce96f87d718eb0660fc3772de85ff21381a418512bd0bce78d0087cb0d12f"


def workers(results):
    files = restore.worker(results)
    recorded = json.loads(files["deployment.json"])
    inputs = restore.read_manifest(files["sources.sha256"])
    extra = restore.read_manifest(files["includes.sha256"])
    assert recorded["tree"] == restore.TREE
    assert len(inputs) == 655 and len(extra) == 7 and not inputs.keys() & extra.keys()
    full = (
        json.dumps(
            dict(recorded, sources=inputs), sort_keys=True, separators=(",", ":")
        )
        + "\n"
    )
    assert sha256(full.encode()).hexdigest() == DEPLOYMENT
    return {k: recorded["binaries"][k] for k in ["ids", "http"]}


def historical_design(folder, binaries):
    """Regenerate the entire non-host design from the staged collector's own logic."""
    sys.path.insert(0, str(folder))
    import common as c

    rows = c.roster()
    assert Counter(row["authority"] for row in rows) == dict(
        v3=1249, hdt=16, hdt_refusal=1, none=1392
    )
    assert len({row["case"] for row in rows}) == c.COUNT == 2658
    stock = c.load(folder / "stock.json", c.STOCK)
    images = c.stores.manifest(
        stock, SEG, c.stores.SEG_BYTES, stock["sha256"][c.stores.DICT]
    )
    design = dict(
        workload=c.MANIFEST,
        eligibility=c.ELIGIBILITY,
        primary=c.PRIMARY,
        secondary=c.hdt.PIN,
        graph=c.base.graph(False),
        kit=c.kit(),
        images=images,
        jobs=c.schedule("off", False),
        binaries=binaries,
        prlimit=PRLIMIT,
        pages="off",
        owned=False,
        cool=True,
        limits=c.limits(),
        delivery=c.DELIVERY,
        monitor=c.MONITOR,
        seed=None,
        recycle_every=0,
    )
    c.validate_design(design)
    digest = sha256(c.packed(design)).hexdigest()
    assert digest == DESIGN and design["kit"] == restore.COLLECTOR
    for change in [
        dict(delivery="legacy"),
        dict(jobs=list(reversed(design["jobs"]))),
        dict(monitor=dict(c.MONITOR, interval_ms=200)),
        dict(seed="another campaign"),
        dict(limits=dict(c.PARAMS, max_rows=100001)),
    ]:
        try:
            c.validate_design(design | change)
        except ValueError:
            pass
        else:
            raise ValueError("design mutation was admitted")
    return digest


def offline(folder):
    def run(*args):
        subprocess.run(
            [sys.executable, "-IBS", "-Werror", *args], cwd=folder, check=True
        )

    run(
        "references/check.py",
        "references/supplement.json",
        "references/pairs.json",
        "references/witness.json",
    )
    for suite in ("negotiation_tests.py", "race_tests.py", "tests.py"):
        run(suite)


def check_final(result):
    final = json.loads(restore.checked(result / "final.json", 4096, FINAL))
    assert set(final) == {"plan", "sweeps", "post_hash"}
    assert final["post_hash"] is True and final["plan"] == PLAN
    assert len(final["sweeps"]) == len(set(final["sweeps"])) == 4
    design = json.loads(restore.checked(result / "design.json", 8192, DESIGN))
    previous = PLAN
    for i, (job, pin) in enumerate(zip(design["jobs"], final["sweeps"], strict=True)):
        seal = json.loads(restore.checked(result / f"seal{i}.json", 8192, pin))
        assert (
            seal["job"] == job and seal["plan"] == PLAN and seal["previous"] == previous
        )
        assert (
            seal["assigned"] == seal["written"] == sum(seal["status"].values()) == 2658
        )
        assert seal["outcome"] == ("complete" if i == 0 else "monitor_error")
        assert seal["issued"] + seal["status"].get("unissued", 0) == 2658
        previous = pin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results",
        type=Path,
        default=restore.ROOT.parent,
        help="directory of public sibling releases",
    )
    parser.add_argument(
        "--stage", type=Path, help="restore exact collector in a fresh directory"
    )
    parser.add_argument(
        "--result", type=Path, help="incidence-caps-01 evidence directory"
    )
    args = parser.parse_args()
    os.umask(0o077)
    results = args.results.resolve(strict=True)
    data = restore.contents(results)
    binaries = workers(results)
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve() / "collector"
        restore.stage(folder, data)
        digest = historical_design(folder, binaries)
        offline(folder)
        print("Verified bounded-v1 design", digest)
    if args.result:
        check_final(args.result)
        print("Matched original closure", FINAL)
    if args.stage:
        restore.stage(args.stage, data)
        print("Restored collector", restore.COLLECTOR)


if __name__ == "__main__":
    main()
