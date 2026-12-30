"""Optional historical export. Requires the sealed private receipts, never starts a worker."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import sys

PINS = {
    "outside": "b11a355caadbadd8d4221c11d1710255701a77a25c93a59dd5faa4d642561376",
    "public": "139099bd55f78699f44b44969a9b06fdcb3142c3367f7d1ebe0ff2a71c5d221a",
    "report": "44b72972fbfdbe17104491f412f7f27257912e0d4895b218981ac2a33d50ce49",
    "kit": "445272b50f110edc601e0b0bb82fbfaa3773e3be3f39bf290473d1b994c32e81",
    "oracle": "1934a6673db782709d6980f98a7917fda4a9de4ae6e1743aa88175f4c3e7c307",
    "reference": "938d567b2b4db155a057bfb89dd2ca0bce64126a1754d47c75a55ceca8cc96bf",
    "roster": "2795a2d2878e60525a996bbc26cbb038cb88f85b03e837bfcc28a60facb8c7e1",
    "driver": "71a187b926444544871e856d8ca7d9b1e00662ddbec689305ea1d6a9de1d751f",
    "design": "f9f7b1700ed917be52612f08f20ed60d72c1cb5b5c016a210e3adb277a11ec1d",
    "ledger": "815cbe93397074d6d7555422568b655773aabce8723eed8319f417fb142d6cde",
}
PROGRAMS = {"http": "triplelight", "ids": "wdbench-ids", "owned": "wdbench-owned"}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(path, pin):
    need(sha(path) == PINS[pin], "wrong " + pin + " manifest")
    files = []
    for line in path.read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        f = path.parent / name
        need(f.resolve() == f and f.is_relative_to(path.parent) and sha(f) == digest, "unsealed member")
        files.append(name)
    return files


def cache(root, packet, inventory):
    """Retain only worker slot, cap, hook cost and ordered page observations."""
    names = sorted(inventory["bytes"])
    target = [(inventory["bytes"][key] + 4095) // 4096 for key in names]
    for w in packet["workers"]:
        if w["reason"] == "blocked":
            continue
        j = w["job"]
        record = json.loads((root / "workers" / f"{j['slot']:06d}" / "worker.json").read_bytes())
        need(record["slot"] == j["slot"] and set(record["hooks"]) == {"before"}, "hook identity")
        h = record["hooks"]["before"]
        cold = j["phase"] == "timed"
        need(h["cap"] == [12 << 30] * 2 and h["free"] >= 4096 << 20, "worker cap")
        need(len(h["prior"]) == int(cold), "unexpected cache passes")
        row = dict(slot=j["slot"], cap_bytes=h["cap"][0], hook_ns=h["dt"], passes=len(h["prior"]))
        if cold:
            att = h["prior"][0]
            pages = att["pages"]
            need(att["state"] == "cold" and att["verified"] is True, "failed cache hook")
            need(
                [f["file"] for f in pages] == names and [f["pages"] for f in pages] == target,
                "cache inventory",
            )
            need(all(x["resident"] == 0 for x in pages), "nonempty page cache")
        for k in range(len(names)):
            row["resident_" + names[k]] = pages[k]["resident"] if cold else ""
        yield row


def build(path, files):
    inventory = {}
    for line in path.read_text(encoding="ascii").splitlines():
        h, key = line.split("  ", 1)
        inventory[key] = h
    for mode, exe in PROGRAMS.items():
        need(inventory["release/" + exe] == files[mode], "wrong release binary")
    for target in ("server", "workers"):
        need(inventory[target + ".rc"] == hashlib.sha256(b"0\n").hexdigest(), "recorded build failure")
    return sha(path)


def main(a):
    verify(a.outside, "outside")
    need((a.capture / "run.rc").read_bytes() == b"2\n", "expected incomplete assignment")
    need((a.capture / "public.rc").read_bytes() == b"0\n", "failed export")
    names = verify(a.capture / "public/SHA256SUMS", "public")
    verify(a.capture / "report/SHA256SUMS", "report")
    verify(a.kit / "SHA256SUMS", "kit")
    verify(a.oracle / "SHA256SUMS", "oracle")
    for filename, key in (("batch.json", "roster"), ("make.py", "design"), ("go.py", "driver")):
        need(sha(a.design / filename) == sha(a.capture / filename) == PINS[key], "changed design")
    ref = runpy.run_path(str(a.oracle / "replay.py"))["check"](a.reference, PINS["reference"])
    sys.path.insert(0, str(a.kit))
    import public

    root = a.capture / "round"
    packet = public.restore(a.capture / "public/observations.json.gz", PINS["ledger"])
    pins = packet["receipts"]
    fresh = public.extract(root, pins["plan_sha"], pins["final_sha"])
    need(public.p.wire(fresh) == public.p.wire(packet), "private audit disagrees")
    inventory = public.p.get(a.kit / "stock.json", pins["inventory_sha"])
    expected = json.loads((a.reference / "expanded.json").read_bytes())
    need(
        sha(a.reference / "pages.json") == pins["pages_sha"]
        and expected == json.loads((a.design / "batch.json").read_bytes())["cases"],
        "reference mismatch",
    )
    need(
        json.loads((a.reference / "launch.json").read_bytes())["sha256"] == inventory["sha256"],
        "oracle snapshot",
    )
    seals = {k: build(getattr(a, k), v) for k, v in packet["builds"].items()}
    requests = [public.p.digest(public.p.query(c)) for c in expected]
    if len(set(requests)) != 13:
        raise ValueError("query roster")
    facts = dict(
        anchors=PINS,
        build_manifests=seals,
        source_sha=public.p.SOURCE,
        requests=requests,
        reference_rows=ref["projected_rows"],
        boundary_cases=ref["boundaries"],
    )
    a.out.mkdir()
    (a.out / "archive").mkdir()
    for name in names + ["SHA256SUMS"]:
        shutil.copyfile(a.capture / "public" / name, a.out / "archive" / name)
    shutil.copyfile(a.kit / "stock.json", a.out / "inventory.json")
    (a.out / "origin.json").write_text(
        json.dumps(facts, indent=2, sort_keys=True) + "\n", encoding="ascii"
    )
    hooks = list(cache(root, packet, inventory))
    with (a.out / "cache.csv").open("x", encoding="ascii", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=hooks[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(hooks)
    print("Replayed", len(packet["workers"]), "assignments and checked", len(hooks), "hooks")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in (
        "capture",
        "outside",
        "kit",
        "design",
        "oracle",
        "reference",
        "stock",
        "candidate",
        "out",
    ):
        cli.add_argument("--" + key, type=lambda path: Path(path).resolve(), required=True)
    main(cli.parse_args())
