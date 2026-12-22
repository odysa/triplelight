"""Verify raw receipts in a private directory before replaying the pinned scripts."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import shutil
import sys
import tarfile


def require(ok, reason):
    if not ok:
        raise ValueError(str(reason))


def sha(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def unpack(path):
    got = set()
    with tarfile.open(path, "r:gz") as archive:
        for entry in archive:
            name = Path(entry.name)
            require(
                entry.isfile()
                and not name.is_absolute()
                and ".." not in name.parts
                and str(name) == entry.name
                and entry.name not in got,
                entry.name,
            )
            got.add(entry.name)
            name.parent.mkdir(parents=True, exist_ok=True)
            require(not any(p.is_symlink() for p in (name, *name.parents)), name)
            with archive.extractfile(entry) as src:
                if name.exists():
                    require(
                        sha(name) == hashlib.file_digest(src, "sha256").hexdigest(),
                        name,
                    )
                else:
                    with name.open("xb") as out:
                        shutil.copyfileobj(src, out)
    return got


def validate(campaign, part):
    got = unpack(part + ".tgz")
    manifest = Path(part + ".inventory")
    files = json.loads(manifest.read_bytes())
    require(
        got == {manifest.name} | {k for k, v in files.items() if v["included"]},
        "partial inventory",
    )
    for name, sig in files.items():
        path = Path(name)
        require(
            re.fullmatch(r"[a-f0-9]{64}", sig["sha256"]) and sig["bytes"] >= 0, name
        )
        if sig["included"]:
            require(
                sig["bytes"] == path.stat().st_size and sha(path) == sig["sha256"], name
            )
    for name in ("protocol.json", "drivers.sha256", "transfer.sha256"):
        require((campaign / name).read_bytes() == Path(name).read_bytes(), name)
    protocol = json.loads(Path("protocol.json").read_bytes())
    require(sha(Path(__file__)) == protocol["offline"], "checker revision")
    require(Path("boot").read_text().strip() == protocol["boot"], "changed boot")
    status = int(Path(part + ".status").read_text())
    print(
        "checked",
        len(got),
        "members",
        sum(m["bytes"] for m in files.values()),
        "bytes",
        "exit",
        status,
    )
    return files, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("part", choices=list("APDEF"))
    args = parser.parse_args()
    files, status = validate(args.campaign, args.part)
    output = Path("output")
    finished = output / args.part / "result.json"
    if not finished.is_file() and status:
        print("incomplete campaign, preserving all receipts")
        return
    sys.path.insert(0, str(args.campaign / "bench/vldb/unified/trial"))
    import order_receipts as audit
    import bridge_run as run

    protocol = audit.strict(Path("protocol.json"))
    require(protocol["boot"] == protocol["source"]["boot"], "source boot")
    if args.part == "A":
        report = run.replay(output, "A", protocol)
    else:
        controls = args.campaign / "receipt-A"
        require(
            sha(controls / "A.tgz")
            == (args.campaign / "A.captured").read_text().split()[0],
            "anchor archive",
        )
        with tempfile.TemporaryDirectory() as tmp:
            joint = Path(tmp)
            shutil.copytree(controls / "output/A", joint / "A")
            shutil.copytree(output / args.part, joint / args.part)
            report = run.replay(joint, args.part, protocol)
    image = f"output/{args.part}/cold-build/image"
    require(
        all(m["included"] or n == image for n, m in files.items()), "receipt omissions"
    )
    if "cold-build" in report["successes"]:
        signature = report["successes"]["cold-build"]["image"]
        require(files.get(image) == dict(signature, included=False), "image digest")
    require(report == audit.strict(finished), "summary mismatch")
    require(status == int(not report["complete"]), "exit mismatch")
    Path("report.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print(
        "successes",
        len(report["successes"]),
        "failures",
        report["failures"],
        "complete",
        report["complete"],
    )


if __name__ == "__main__":
    main()
