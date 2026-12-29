"""Export and authenticate redacted text archives. Only the export command needs private inputs."""

import argparse
import base64
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
DATA = HERE / "evidence"
PROFILES = (
    "small",
    "expanded",
    "control32",
    "pressure32",
    "control40",
    "pressure40",
    "boundary64",
    "boundary2",
    "boundary1",
    "guard1",
)
# Hash uncompressed JSON to support re-packing with a different gzip implementation.
REDACTED = {
    "boundary1": "991035aabe0daa87b0db761a32b69cc765b0347057edfa9fe2c0528cb93dd033",
    "boundary2": "318e796227ece6af9c029ccc54032779ffcf7142ad22ffd98a31c4a04871691e",
    "boundary64": "2a88020d9f6b186be92b87f10ded99c3381b99251a156a2321f1c9fc0fcd959e",
    "control32": "a16aa334d2ccb596180c10bed69c9ad5875a733bb1a349412c2119d54fc96912",
    "control40": "2458dcfaa357c01ec9adf939888fa4f6bdc393bf6cab2558a49a2a72bd013160",
    "expanded": "96846965961bd049b69a3529c1b5664980f2bd0ff9e1c5d2f8d8d33a9ba28fd1",
    "guard1": "5333b84b7c8f7cf4bf8f606cd9896558dc2e6a58546f6e4447885b2349f557c0",
    "pressure32": "1599fb27624a3c856829e9f57539c53c8638f0970b7d0ee7151319985c1a3bc1",
    "pressure40": "8ca03133288c6d2212d520528c75d3b4f3e7f948741640edeb2a64196e840138",
    "small": "b8d5396170bb4b791610a4afa9c2b3236e45003e4fbafce1872a7e4b283f80d3",
}
ROOTS = {
    "reg01.sha": "f694e44069aa2f2060b3bb78f3481a8a711448d5724fa2ad1b1df736d1885acb",
    "replay01/SHA256SUMS": "3e33842b71f37b4490f810d4d57240b2509c90e085314210ce59bc5a42c40c0a",
    "MATCHED01": "2ce1e4635527e4adfc933db327e4825d52f81ec9989744b2f9ad061e6b186cbe",
    "capture01/SHA256SUMS": "dc0200fbf2d240472fe4675741b29711a9c7ab3565de9432f660b0a6c8e73b2a",
    "synthetic01/SHA256SUMS": "3fe872cb022d4b0d1410057142020efbe8052ca031b0835486bd7d9733354a99",
    "independent/SHA256SUMS": "bf552597e9d7186ea29c65a56c2b640699ea3977d3d1a54b060720690dbaf1b2",
}


def check(value, why):
    if not value:
        raise ValueError(why)


def sha(data):
    return sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def bytes_at(path, expected):
    check(path.is_file() and not path.is_symlink(), path.name)
    raw = path.read_bytes()
    check(sha(raw) == expected, "digest " + path.name)
    return raw


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def decode(data):
    obj = json.loads(data)
    check(encode(obj) == (data.encode() if isinstance(data, str) else data), "canonical JSON")
    return obj


def listing(data):
    result = {}
    for line in data.decode().splitlines():
        signature, name = line.split("  ", 1)
        name = name.removeprefix("./")
        check(name and name not in result and re.fullmatch("[a-f0-9]{64}", signature), "manifest")
        check(
            not Path(name).is_absolute() and ".." not in Path(name).parts and str(Path(name)) == name,
            "member",
        )
        result[name] = signature
    return result


def copy(out, name, data):
    target = out / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(data)


def headers(source, independent, out):
    for name, digest in ROOTS.items():
        path = independent / "SHA256SUMS" if name.startswith("independent/") else source / name
        raw = bytes_at(path, digest)
        destination = "replay.sha" if name == "replay01/SHA256SUMS" else name
        copy(out, destination, raw)
        if destination in ("reg01.sha", "replay.sha"):
            continue
        for item, h in listing(raw).items():
            copy(out, str(Path(name).parent / item), bytes_at(path.parent / item, h))
    reg = listing((out / "reg01.sha").read_bytes())
    rep = listing((out / "replay.sha").read_bytes())
    src = bytes_at(source / "replay01/source.sha", rep["source.sha"])
    copy(out, "trial.sha", src)
    for name in ("PLAN.md", "release.sha", "kit.sha", "source.sha"):
        copy(out, name, bytes_at(source / "registration01" / name, reg[name]))
    bytes_at(source / "registration01/boot", reg["boot"])
    return reg, rep, listing(src)


def sanitized(path, data, prefix):
    if path in ("before", "after"):
        # Keep numeric disk and load observations without identifying a volume.
        lines = data.splitlines(keepends=True)
        check(len(lines) == 3 and lines[-1].startswith("/"), "volume record")
        lines[-1] = re.sub(r"^\S+(\s+.*\s+)\S+\n$", r"DEVICE\1MOUNT\n", lines[-1])
        return "".join(lines)
    text = data.replace(prefix, "ROOT".ljust(len(prefix), "_"))
    check(len(text.encode()) == len(data.encode()), "stderr offsets")
    return text


def answers(folder, name):
    path = Path("capture01") / "python3.12-archive" / (name + ".json.gz")
    a = (folder / path).read_bytes()
    b = (folder / str(path).replace("3.12", "3.14")).read_bytes()
    check(a[9] == 19 and b[9] == 255 and a[:9] + a[10:] == b[:9] + b[10:], "gzip OS header")
    return decode(gzip.decompress(a))


def pack(source, independent, out):
    out.mkdir()
    reg, rep, trial = headers(source, independent, out)
    for name in PROFILES:
        saved = {}
        modified = {}
        left = name + "/"
        start = decode((source / "trial01" / name / "run/start.json").read_bytes())
        prefix = start["output"].removesuffix(f"/trial01/{name}/run")
        check(prefix.startswith("/") and len(prefix) >= 8 and prefix != start["output"], "root")
        archive = "capture01/python3.14-archive/" + name + ".json.gz"
        copy(out, archive, (source / archive).read_bytes())
        body = answers(out, name)["bodies"]
        for group, entries in (("registration01", reg), ("trial01", trial)):
            for key, h in entries.items():
                if not key.startswith(left):
                    continue
                rel = key.removeprefix(left)
                data = bytes_at(source / group / key, h)
                if rel.startswith("run/bodies/"):
                    code = rel.split("/")[-1]
                    check(data == base64.b64decode(body[code], validate=True), "independent body")
                    continue
                if rel.startswith("run/store/") or rel == "plan/graph.nt":
                    continue
                text = sanitized(rel, data.decode(), prefix)
                check(rel not in saved and prefix not in text, "unsafe record")
                if h != sha(text):
                    modified[rel] = sha(text)
                saved[rel] = text
        for ver in ("3.12", "3.14"):
            for ext in ("json", "rc", "err"):
                filename = f"python{ver}-{name}.{ext}"
                raw = bytes_at(source / "replay01" / filename, rep[filename]).decode()
                check(saved.setdefault("replay." + ext, raw) == raw, "version drift")
        payload = encode(dict(name=name, files=saved, redacted=modified))
        with (out / (name + ".json.gz")).open("xb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=6) as stream:
                stream.write(payload)


def integrity(folder=DATA):
    for original, h in ROOTS.items():
        path = folder / ("replay.sha" if original == "replay01/SHA256SUMS" else original)
        members = listing(bytes_at(path, h))
        if original not in ("reg01.sha", "replay01/SHA256SUMS"):
            for member, digest in members.items():
                bytes_at(path.parent / member, digest)
    reg = listing((folder / "reg01.sha").read_bytes())
    rep = listing((folder / "replay.sha").read_bytes())
    trial = listing(bytes_at(folder / "trial.sha", rep["source.sha"]))
    for name in ("PLAN.md", "release.sha", "kit.sha", "source.sha"):
        bytes_at(folder / name, reg[name])
    bytes_at(folder / "synthetic01/SOURCE.sha256", reg["source.sha"])
    return reg, rep, trial


def load(name, manifests, folder=DATA):
    reg, rep, trial = manifests
    with gzip.open(folder / (name + ".json.gz"), "rb") as data:
        raw = data.read(6 << 20)
    check(len(raw) < 6 << 20, "oversized runtime")
    check(sha(raw) == REDACTED[name], "redacted runtime")
    payload = decode(raw)
    check(payload["name"] == name, "profile")
    saved = payload["files"]
    plan = decode(saved["plan/plan.json"])
    changes = dict(payload["redacted"])
    masked = {
        "after",
        "before",
        "run/build.launch",
        "run/verify.launch",
        "run/start.json",
        "plan/plan.json",
    }
    for job in plan["schedule"]:
        stem = "run/" + job["name"] + "/"
        masked.add(stem + "launch.json")
        if job["api"] == "http":
            masked.add(stem + "stderr")
    check(masked == changes.keys(), "redactions")
    expected = set()
    for entries in (reg, trial):
        for key, h in entries.items():
            if not key.startswith(name + "/"):
                continue
            rel = key.split("/", 1)[1]
            if rel.startswith(("run/store/", "run/bodies/")) or rel == "plan/graph.nt":
                continue
            check(sha(saved[rel]) == changes.get(rel, h), "member " + rel)
            expected.add(rel)
    for ext in ("json", "rc", "err"):
        expected.add("replay." + ext)
        for ver in ("3.12", "3.14"):
            check(sha(saved["replay." + ext]) == rep[f"python{ver}-{name}.{ext}"], "earlier report")
    check(
        saved.keys() == expected and saved["replay.rc"] == "0\n" and not saved["replay.err"],
        "runtime inventory",
    )
    return saved


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("independent", type=Path)
    cli.add_argument("new_directory", type=Path)
    args = cli.parse_args()
    pack(args.source, args.independent, args.new_directory)
