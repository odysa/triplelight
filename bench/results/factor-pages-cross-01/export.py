"""Optional private receipt audit for the original custodians. No worker or graph access."""

import argparse
import csv
import json
from pathlib import Path
import runpy
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as p
from contract import require

TABLES = (
    "summary.json",
    "storage.csv",
    "failures.csv",
    "work.csv",
    "weighted.csv",
    "suffix.csv",
    "layout.csv",
    "providers.csv",
    "latency.csv",
)


def verify(manifest, pin):
    members = p.members(manifest, pin)
    for name, key in members.items():
        path = manifest.parent / name
        require(
            path.resolve() == path and path.is_relative_to(manifest.parent) and p.sha(path) == key,
            "unsealed member",
        )
    return members


def hook_rows(root, packet):
    inv = packet["inventory"]
    expected = p.resident_fields(inv)
    files = [key for kind in p.LAYOUTS for key in sorted(inv[kind]["bytes"])]
    require(len(files) == 8, "store scope")
    for item in packet["workers"]:
        if item["reason"] == "blocked":
            continue
        job = item["job"]
        worker = json.loads((root / "workers" / f"{job['slot']:06d}" / "worker.json").read_bytes())
        require(worker["slot"] == job["slot"] and set(worker["hooks"]) == {"before"}, "hook identity")
        h = worker["hooks"]["before"]
        require(h["cap"] == [12 << 30] * 2 and h["free"] >= 4096 << 20, "process budget")
        prior = h["prior"]
        timed = job["phase"] == "timed"
        require((1 <= len(prior) <= 3) if timed else not prior, "prelaunch pass count")
        row = dict(slot=job["slot"], cap_bytes=h["cap"][0], hook_ns=h["dt"], passes=len(prior))
        for i, att in enumerate(prior):
            pages = att["pages"]
            require(att["state"] == "cold" and att["verified"] == (i == len(prior) - 1), "pass result")
            require(
                [r["file"] for r in pages] == files
                and [r["pages"] for r in pages] == list(expected.values()),
                "inventory coverage",
            )
            require(all(r["resident"] == 0 for r in pages) == att["verified"], "residency")
        row.update(
            {k: prior[-1]["pages"][i]["resident"] if timed else "" for i, k in enumerate(expected)}
        )
        yield row


def release(a):
    anchors = p.ANCHORS
    pin = anchors[a.run]
    archive = a.capture / "public"
    root = a.capture / "round"
    verify(a.outside, pin["outside"])
    require(
        (a.capture / "run.rc").read_bytes() == b"2\n"
        and (a.capture / "public.rc").read_bytes() == b"0\n",
        "historical incomplete run or export status",
    )
    verify(archive / "SHA256SUMS", pin["archived"])
    verify(a.capture / "report" / "SHA256SUMS", pin["report"])
    for name, k in (("go.py", "driver"), ("make.py", "design"), ("batch.json", "roster")):
        require(p.sha(a.capture / name) == pin[k], "roster sources")
    verify(a.kit / "SHA256SUMS", anchors["kit"])
    verify(a.oracle / "SHA256SUMS", anchors["oracle"])
    ref = runpy.run_path(str(a.oracle / "replay.py"))["check"](a.reference, anchors["reference"])
    require(ref["projected_rows"] == 2354, "oracle count")
    sys.path.insert(0, str(a.kit))
    import public

    sealed = public.restore(archive / "observations.json.gz", pin["ledger"])
    fresh = public.extract(root, pin["plan"], pin["closure"])
    require(p.wire(sealed) == p.wire(fresh), "original receipt disagreement")
    cases, jobs = p.register(a.run, sealed)
    require([r["job"] for r in sealed["workers"]] == jobs, "schedule")
    require(
        p.sha(a.reference / "pages.json") == sealed["receipts"]["pages_sha"]
        and json.loads((a.reference / "expanded.json").read_bytes()) == cases,
        "storage reference",
    )
    require(
        json.loads((a.reference / "launch.json").read_bytes())["sha256"]
        == sealed["inventory"]["v5"]["sha256"],
        "reference store",
    )
    require(
        public.p.SOURCE == anchors["source_sha"]
        and [p.digest(public.p.query(c)) for c in cases] == anchors["requests"],
        "bounded request identity",
    )
    artifacts = p.members(a.artifacts, anchors["artifacts"])
    for api, name in public.p.APIS.items():
        require(artifacts["release/" + name] == sealed["builds"]["candidate"][api], "wrong executable")
    for kind in ("server", "workers"):
        require(artifacts[kind + ".rc"] == p.digest(b"0\n"), "build failure")
    rows = list(hook_rows(root, sealed))
    a.out.mkdir()
    for name in (*TABLES, "observations.json.gz"):
        shutil.copyfile(archive / name, a.out / name)
    shutil.copyfile(archive / "SHA256SUMS", a.out / "original.sha256")
    with (a.out / "cache.csv").open("x", encoding="ascii", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    require(p.sha(a.out / "cache.csv") == pin["cache"], "cache receipt drift")
    print(a.run, "jobs", len(jobs), "hooks", len(rows), "cache", p.sha(a.out / "cache.csv"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run", required=True, choices=["pilot", "full"])
    for key in ("capture", "outside", "kit", "oracle", "reference", "artifacts", "out"):
        cli.add_argument("--" + key, required=True, type=lambda name: Path(name).resolve())
    release(cli.parse_args())
