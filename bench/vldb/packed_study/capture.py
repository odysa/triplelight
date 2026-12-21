"""Copy checked campaign evidence without the runner's private paths."""
from hashlib import sha256
import gzip
import json
from pathlib import Path
import re
import sys


def resources(source):
    lines = source.read_text().splitlines()
    if not lines[0].lstrip().startswith("Command being timed: "):
        raise ValueError("missing GNU time command")
    data = dict(line.strip().rsplit(": ", 1) for line in lines[1:])
    clock = data["Elapsed (wall clock) time (h:mm:ss or m:ss)"]
    seconds = 0
    for part in clock.split(":"):
        seconds = seconds * 60 + float(part)
    return dict(seconds=seconds, user_s=float(data["User time (seconds)"]),
                system_s=float(data["System time (seconds)"]),
                max_rss_kib=int(data["Maximum resident set size (kbytes)"]),
                output_blocks=int(data["File system outputs"]),
                exit=int(data["Exit status"]))


def inventory(root, stores, name):
    files = {}
    for line in (root / (name + ".files")).read_text().splitlines():
        path, size, blocks = line.split()
        files[Path(path).name] = dict(size=int(size), allocated=int(blocks) * 512)
    for line in (root / (name + ".sha256")).read_text().splitlines():
        digest, path = line.split()
        key = Path(path).name
        data = (stores / name / key).read_bytes()
        if sha256(data).hexdigest() != digest or len(data) != files[key]["size"]:
            raise ValueError("stored bytes changed")
        files[key]["sha256"] = digest
        if key != "MANIFEST":
            files[key]["identity"] = data[-32:].hex()
    store = dict(files=files)
    if name != "v5":
        store["comparison"] = json.loads((root / (name + "-check.log")).read_bytes())
    return store


def capture(root, stores):
    checksums = (root / "CHECKSUMS").read_bytes()
    checked = set()
    for line in checksums.decode().splitlines():
        digest, name = line.split()
        if name in checked or Path(name).name != name or sha256((root / name).read_bytes()).hexdigest() != digest:
            raise ValueError("duplicate, unsafe or modified receipt")
        checked.add(name)
    if checked != {p.name for p in root.iterdir()} - {"CHECKSUMS"}:
        raise ValueError("unlisted files")
    description, kernel = (root / "case").read_text().splitlines()
    labels = dict(pair.split("=") for pair in description.split())
    binaries = {"main": {}, "candidate": {}}
    if labels["case"] == "multi":
        labels["legacy"] = "mix12"
        binaries["legacy"] = {}
    for line in (root / "bins").read_text().splitlines():
        digest, path = line.split()
        parts = Path(path).parts
        arm = next(a for a in binaries if labels[a] in parts)
        executable = "/".join(parts[parts.index(labels[arm]) + 1:])
        if executable in binaries[arm]:
            raise ValueError("repeated executable")
        binaries[arm][executable] = digest
    return dict(format="packed-campaign-v1", checksums_sha256=sha256(checksums).hexdigest(),
                boot=(root / "boot").read_text().strip(), kernel=kernel, build=labels,
                source=(root / "source").read_text().split()[0], binaries=binaries,
                status=[line.split() for line in (root / "status").read_text().splitlines()],
                usage={p.stem: resources(p) for p in sorted(root.glob("*.resources"))},
                stores={p.stem: inventory(root, stores, p.stem) for p in sorted(root.glob("*.files"))},
                panels={p.stem: json.loads(p.read_bytes()) for p in sorted(root.glob("*.json"))
                        if not p.stem.endswith((".vs-main", ".vs-off"))})


if __name__ == "__main__":
    payload = json.dumps(capture(Path(sys.argv[1]), Path(sys.argv[2])), separators=(",", ":")).encode()
    if re.search(rb"/(?:home|Users|private|tmp|root)/|[Tt]oken=", payload):
        raise SystemExit("private data in receipt")
    with Path(sys.argv[3]).open("xb") as out:
        out.write(gzip.compress(payload, compresslevel=9, mtime=0))
