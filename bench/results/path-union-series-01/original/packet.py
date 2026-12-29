"""Repackage just the two committed synthetic captures, or read their public text archives."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
PROFILES = ("small", "expanded", "control", "pressure")
LOCK = {
    "01": (
        "pilot",
        "7f6d8ca04fb9e45c967ab29f7f980c2f0fabf9ad14266af82e092c41593f8cd1",
        "a808ba0ad94ba572b515720e1873b866be77595025a20f34de0af8530f427d4b",
    ),
    "02": (
        "strict",
        "015095b7345b5f67387218a53f06551b090c51a229b866051179eac5d0489d72",
        "07cfcd8810f293f89f020cf79203d3bc71e99c710481696815f5ee1a1b402ce4",
    ),
}


def check(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"


def decode(raw):
    data = json.loads(raw)
    check(encode(data) == raw, "JSON not canonical")
    return data


def index(raw):
    items = {}
    for line in raw.splitlines():
        h, path = line.split("  ", 1)
        path = path.removeprefix("./")
        check(
            re.fullmatch("[a-f0-9]{64}", h)
            and path
            and path not in items
            and path == str(Path(path))
            and ".." not in Path(path).parts
            and not Path(path).is_absolute(),
            "manifest syntax",
        )
        items[path] = h
    return items


def normalize(prefix, path, data):
    """Keep offsets into stderr and preserve every numeric load and disk observation."""
    if path.endswith(("/before", "/after")):
        lines = data.splitlines(keepends=True)
        check(len(lines) == 3 and lines[-1].startswith("/"), "df shape")
        lines[-1] = re.sub(r"^\S+(\s+.*\s+)\S+\n$", r"DEVICE\1MOUNT\n", lines[-1])
        return "".join(lines)
    text = data.replace(prefix, "ROOT".ljust(len(prefix), "_"))
    check(len(text.encode()) == len(data.encode()), "offsets")
    return text


def read_sources(base, n):
    _, registration, replay = LOCK[n]
    reg = (base / f"reg{n}.sha").read_text()
    rep = (base / f"replay{n}" / "SHA256SUMS").read_text()
    check(sha(reg) == registration and sha(rep) == replay, "unknown registration or replay")
    source = (base / f"replay{n}" / "source.sha").read_text()
    check(index(rep)["source.sha"] == sha(source), "source commitment")
    root = decode((base / f"trial{n}" / "small" / "run" / "start.json").read_text())["output"]
    prefix = root.removesuffix(f"/trial{n}/small/run")
    check(root != prefix and prefix.startswith("/") and len(prefix) >= 8, "unrecognized root")
    payload = {"registration.sha": reg, "replay/SHA256SUMS": rep}
    changes = {}
    for group, listing in (("registration", reg), ("trial", source), ("replay", rep)):
        folder = base / (group + n)
        expected = index(listing)
        actual = {str(f.relative_to(folder)) for f in folder.rglob("*") if f.is_file()}
        check(
            actual == set(expected) | ({"SHA256SUMS"} if group == "replay" else set()), "incomplete input"
        )
        for path, h in expected.items():
            data = (folder / path).read_bytes()
            check(sha(data) == h, "source mismatch " + path)
            if "/store/" in path:
                continue
            if path == "pressure/plan/graph.nt":
                check(expected["control/plan/graph.nt"] == h, "pressure graph drift")
                continue
            if group == "replay" and path.startswith("python3.14-") and path.endswith(".json"):
                check(expected[path.replace("3.14", "3.12")] == h, "replay version drift")
                continue
            name = f"{group}/{path}"
            raw = normalize(prefix, name, data.decode())
            check(prefix not in raw, "unredacted path")
            if sha(raw) != h:
                changes[name] = sha(raw)
            payload[name] = raw
    return dict(files=payload, redacted=changes, sequence=n)


def build(source, out):
    out.mkdir()
    for n, (label, _, _) in LOCK.items():
        payload = read_sources(source, n)
        directory = out / label
        directory.mkdir()
        raw = encode(payload).encode()
        with (directory / "observations.json.gz").open("xb") as file:
            with gzip.GzipFile(filename="", mode="wb", fileobj=file, compresslevel=5, mtime=0) as zipped:
                zipped.write(raw)
        (directory / "PLAN.md").write_text(payload["files"]["registration/PLAN.md"])
        (directory / "payload.sha256").write_text(sha(raw) + "\n")


def load(n):
    label, reg, rep = LOCK[n]
    directory = HERE / "captures" / label
    with gzip.open(directory / "observations.json.gz", "rb") as file:
        raw = file.read(13 << 20)
    check(
        len(raw) < (13 << 20) and sha(raw) + "\n" == (directory / "payload.sha256").read_text(),
        "payload digest",
    )
    data = decode(raw.decode())
    files = data["files"]
    check(
        data["sequence"] == n
        and sha(files["registration.sha"]) == reg
        and sha(files["replay/SHA256SUMS"]) == rep,
        "campaign",
    )
    changed = dict(data["redacted"])
    expected_changes = set()
    for profile in PROFILES:
        base = f"trial/{profile}/"
        expected_changes.add(f"registration/{profile}/plan/plan.json")
        expected_changes.update(
            base + suffix
            for suffix in ("before", "after", "run/start.json", "run/build.launch", "run/verify.launch")
        )
        for job in decode(files[f"registration/{profile}/plan/plan.json"])["schedule"]:
            stem = base + "run/" + job["name"] + "/"
            expected_changes.add(stem + "launch.json")
            if job["api"] == "http":
                expected_changes.add(stem + "stderr")
    check(expected_changes == changed.keys() and len(changed) == 360, "normalization inventory")
    required = {"registration.sha", "replay/SHA256SUMS"}
    for prefix, listing in (
        ("registration", "registration.sha"),
        ("trial", "replay/source.sha"),
        ("replay", "replay/SHA256SUMS"),
    ):
        for name, h in index(files[listing]).items():
            key = prefix + "/" + name
            if "/store/" in key:
                continue
            if key == "registration/pressure/plan/graph.nt":
                key = key.replace("/pressure/", "/control/")
            if prefix == "replay" and name.endswith(".json"):
                key = key.replace("3.14", "3.12")
            if key in changed:
                check(
                    key.endswith(
                        (
                            "/after",
                            "/before",
                            "/launch.json",
                            "/stderr",
                            "/plan.json",
                            "/start.json",
                            ".launch",
                        )
                    ),
                    "unexpected normalization",
                )
                new = changed.pop(key)
                check(new != h, "spurious normalization")
                h = new
            check(sha(files[key]) == h, key)
            required.add(key)
    check(not changed and set(files) == required, "payload inventory")
    check(files["registration/PLAN.md"] == (directory / "PLAN.md").read_text(), "preregistration")
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Convert the two original local campaigns with registered hashes."
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source, args.output)
