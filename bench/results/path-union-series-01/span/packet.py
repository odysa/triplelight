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
    "small": "9639bd9f741cd5915502f2e50b32468dd2fb0c3ce5228aba8a6a31a52dd68944",
    "expanded": "7a66e118007d39e043ec3116ce16373ae8333499bba9ecb1f6dbee5700c45c65",
    "control32": "ec7533b11b718b784a2a601bf4f5f2f56b1366ae9e8e74fca3340258e62d5da1",
    "pressure32": "eeebd66457013fc280ff819fadb7544f2e4965a72d82943538bd04ad06b57fd0",
    "control40": "e19b148ad38997d5bc228a3192df86ce9852b4bfc994d953800b2d8274a8f0d3",
    "pressure40": "a161cccfb0d31bb61b0997ff94dfc53830ddcaf3693421be731f95482752591e",
    "boundary64": "e9e9235d889f382d5c04fc822dec6d48649c6e57bb4df6cba56c5cb17fc67477",
    "boundary2": "c5b92ed6d4aa4d88519d580a9cfc154071d2b562012f0b466fff59d0585e040a",
    "boundary1": "07ea8a4c195cfb87d725a562c804d94b52e2c60a7ab36a1a142df22024895e7d",
    "guard1": "658b70c85d72de6a1c075733bf9d08573d3f561ee22722cddfde6965975b3b58",
}
INDEX = "d5bc19c4a0141bd825f576d08766cf82145b34f941ca714ab57cc20cf25a0616"
PRIVATE = "f0e2f9af8434e681a59f27f107eb68ed8fe5c985e491a4ca996c18bc386c8c7f"
ROOTS = {
    "VERIFIED01": "c5876169588c17765ee3e1448d6af9a646ba6ddf54ce8ad820c0f27a9345ffc0",
    "PRE01": "d967f198cd7d091245993323c9057de32248e0a2b8795b728e293dcda7822a35",
    "truth01/SHA256SUMS": "15e0504da4dddf3e78551d83e91ad5bd94a87af1a58d1c23802c98450e2f2bc1",
    "synthetic01/SHA256SUMS": "4ad192e585f8870ef775ddc6d8414b5d3e34e151f136948ff2980031ee667316",
    "independent/SHA256SUMS": "83fb950aef0b813fe5ee8a1e0775437bea2d4653b4c2db2acb15f1a70157de39",
}
REG = "matrix01/registration.json"
DUPLICATES = {"replay-python3.12.json": "truth01.json", "replay-python3.14.json": "truth01.json"}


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


def headers(root, synthetic, independent, out):
    for original, h in ROOTS.items():
        path = {
            "synthetic01/SHA256SUMS": synthetic / "SHA256SUMS",
            "independent/SHA256SUMS": independent / "SHA256SUMS",
        }.get(original, root / original)
        raw = bytes_at(path, h)
        copy(out, original, raw)
        for name, code in listing(raw).items():
            rel = Path(original).parent / name
            binary = bytes_at(path.parent / name, code)
            if str(rel) in ROOTS or name in DUPLICATES or name == REG:
                continue
            copy(out, rel, binary)
    check(
        bytes_at(
            root / "intake01.diff", listing((synthetic / "PATCH.sha256").read_bytes())["treatment.diff"]
        ),
        "source",
    )
    check(
        (root / "SOURCE.sha256").read_bytes() == (synthetic / "SOURCE.sha256").read_bytes(), "source list"
    )


def redact(raw, prefix, key):
    text = raw.decode().replace(prefix, "ROOT".ljust(len(prefix), "_"))
    check(len(text.encode()) == len(raw) and prefix not in text, "fixed byte offsets")
    if key.endswith("/receipt.json"):
        item = decode(text)
        check(item.pop("pid") > 0, "child process ID")
        return encode(item).decode()
    if key in {"run/start.json", "run/final.json", "run.log"}:
        item = decode(text)
        item["host"] = {"utc": item["host"]["utc"]}
        return encode(item).decode()
    return text


def read_gzip(path, limit):
    with gzip.open(path, "rb") as data:
        raw = data.read(limit + 1)
    check(len(raw) <= limit, "oversized stream")
    return raw


def answers(folder, name):
    return decode(read_gzip(folder / "truth01" / (name + ".json.gz"), 16 << 20))


def package(folder, archive, prefix):
    out = {}
    hashes = {}
    omitted = set()
    for path in sorted(folder.rglob("*")):
        check(not path.is_symlink(), "unexpected link")
        if path.is_dir():
            continue
        key = path.relative_to(folder).as_posix()
        raw = path.read_bytes()
        tag = sha(raw)
        if key.startswith(("run/bodies/", "run/errors/")):
            _, section, code = key.split("/")
            check(
                code == tag and base64.b64decode(archive[section][code], validate=True) == raw,
                "response hash",
            )
            omitted.add((section, code))
            continue
        if key.startswith("run/store/") or key == "plan/graph.nt":
            hashes[key] = tag
            continue
        out[key] = redact(raw, prefix, key)
        if sha(out[key]) != tag:
            hashes[key] = tag
    check(omitted == {(part, key) for part in ("bodies", "errors") for key in archive[part]}, "body roster")
    for worker, *seals in archive["workers"]:
        directory = f"run/{worker}/"
        for file, h in zip(("samples.jsonl", "stderr", "launch.json", "receipt.json"), seals, strict=True):
            key = directory + file
            check(hashes.get(key, sha(out[key])) == h, "worker commitments")
    check(hashes["plan/plan.json"] == archive["plan"], "profile seal")
    return encode(dict(files=out, original=hashes))


def pack(root, synthetic, independent, out):
    out.mkdir()
    headers(root, synthetic, independent, out)
    reg = bytes_at(root / REG, PRIVATE)
    for step in ("run", "report"):
        bytes_at(root / f"matrix01/{step}.started", PRIVATE)
    index = redact(reg, str(root), REG).encode()
    copy(out, "registration.json", index)
    print("INDEX =", repr(sha(index)))
    hashes = {}
    for profile in PROFILES:
        raw = package(root / "matrix01" / profile, answers(out, profile), str(root))
        hashes[profile] = sha(raw)
        with (out / (profile + ".json.gz")).open("xb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=6) as stream:
                stream.write(raw)
    print("REDACTED =", hashes)


def integrity(folder=DATA):
    for original, h in ROOTS.items():
        path = folder / original
        for name, digest in listing(bytes_at(path, h)).items():
            if name == REG:
                check(digest == PRIVATE, "original index pin")
                continue
            bytes_at(path.parent / DUPLICATES.get(name, name), digest)
    index = decode(bytes_at(folder / "registration.json", INDEX))
    check(index["kit"] == ROOTS["synthetic01/SHA256SUMS"] and index["assigned"] == 17892, "producer")
    report = decode((folder / "matrix01/report.json").read_bytes())
    check(report["seal"] == PRIVATE and report["uniform_recorded_host"] is True, "original matrix")
    check(tuple(r["name"] for r in report["profiles"]) == PROFILES, "report roster")
    return index, {p["name"]: p for p in report["profiles"]}


def load(name, folder=DATA):
    raw = read_gzip(folder / (name + ".json.gz"), 12 << 20)
    check(sha(raw) == REDACTED[name], "runtime " + name)
    packet = decode(raw)
    files, original = packet["files"], packet["original"]
    items = {
        "plan/plan.json",
        "run/start.json",
        "run/verify.launch",
        "run/build.launch",
        "run/final.json",
        "run.log",
        "plan/graph.nt",
    }
    for job in decode(files["plan/plan.json"])["schedule"]:
        prefix = "run/" + job["name"] + "/"
        items.update(prefix + f for f in ("launch.json", "receipt.json"))
        if job["api"] == "http":
            items.add(prefix + "stderr")
    items.update("run/store/" + p for p in decode(files["run/snapshot.json"]))
    check(items == original.keys(), "redactions or inventory")
    check(
        files["report.rc"] == "0\n" and not files["freeze.err"] and not files["report.err"],
        "producer reports",
    )
    return files, original


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "synthetic", "independent", "out"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    pack(args.root.resolve(), args.synthetic, args.independent, args.out)
