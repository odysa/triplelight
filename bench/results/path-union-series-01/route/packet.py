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
PROFILES = {
    "01": (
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
    ),
    "02": ("adversary",),
}
ROOTS = {
    "VERIFIED01": "adbb6d56d01c71e0ef6436a51870f6dadf7b9deda98efa86fa18fef37bd4dd70",
    "VERIFIED02": "3c5e778d9be299068d2f5c610c94f5164621192bdd5fed61995537a95b482936",
    "PRE01": "1e56d0b9395e9ae2f0d361d8d1671b2fabd3da2e3103feb9fc627e987b9b21a8",
    "PRE02": "2d7f98071edca91aa33114898bec24bee72de729be7ca9758220ca7574f0f8a3",
    "truth01/SHA256SUMS": "56ba3edab610d4004ee9ae84a176cc668a4b3030944a5393bbf9b07fed6a09d4",
    "truth02/SHA256SUMS": "721a29e857a7a1e7222b90704c861139d008c33d02003fd6799621d7d3d704eb",
    "synthetic/SHA256SUMS": "4eab2a02ca830f94ffc574bf6653a3800b378c5da2ab453b8679bf1581d22efe",
    "independent/SHA256SUMS": "2ce1d2b311c36a00ea75c43c077942909d81eaed8f07b5a408ccefca8ee11114",
}
PRIVATE = {
    "01": "a3c8ae35520dca8f3817a4bc84a67e1526715a239478f2f95fc09d5484d0405c",
    "02": "374b1c92c9bb2280ebf2cc6315316b906017f6058b1b6d2afc9c11414427e215",
}
# Hash canonical JSON rather than the gzip envelope of the public projection.
INDEX = {
    "01": "44c180fcf4c29963ad3bbcbed58336c37b6efb9e0ad6f1b05d092f39a620db15",
    "02": "7486e15f299afb777ac9a01e01a521efe348e48990e8d258477dfd37a1a0c70f",
}
REDACTED = {
    "small": "dbe418bece306f2ae19778f0748ceff018d545b669921d51993379dcd1732ef2",
    "expanded": "8cc716cf94c5e89559e1540184c7c5a4f48f2cec5662e6d7228409315eebc695",
    "control32": "9c0e1f3436aaa8f9573180a8e51304afc6a6875a1a3682188bf30844c1877cad",
    "pressure32": "7bfc87b30d2703c73a36cd9463089f00e36426c954c908b2906432150eb73037",
    "control40": "edc3e22d086fed9f2041907b0c7f2141ee42523b85afa1d8452809dfec452c83",
    "pressure40": "5f5facab6bae1ddd3945a48c7ca76acdb70e7276cb4f2b1eadc174db93fd7741",
    "boundary64": "20655fd0fcda71b8f67d6655022aaef741a02a47b61abfaf4af370f1973dad41",
    "boundary2": "38bd6358affb18c238ba0174c4c9e6a35556b0c0f4041f3ddda4bca78a7dd886",
    "boundary1": "ef564caea1ac044eea5e2f37234ccaf5552b4cd6fa0342df068f189bff357868",
    "guard1": "de83dd72e47b5525067b64c13ac128af1de124cb1d87a702f41ed9e31f9532cf",
    "adversary": "62a188416b83860b905e13646725b565d7b6a06381e57e4546eb21bd64a1c27b",
}


def study(name):
    return "02" if name == "adversary" else "01"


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
    extras = {}
    for original, h in ROOTS.items():
        path = {
            "synthetic/SHA256SUMS": synthetic / "SHA256SUMS",
            "independent/SHA256SUMS": independent / "SHA256SUMS",
        }.get(original, root / original)
        raw = bytes_at(path, h)
        copy(out, original, raw)
        for name, code in listing(raw).items():
            rel = Path(original).parent / name
            binary = bytes_at(path.parent / name, code)
            if str(rel) in ROOTS or name in ("matrix01/registration.json", "matrix02/registration.json"):
                continue
            if name.endswith((".log", ".err", ".rc")):
                extras[name] = binary.decode()
            elif alias(name) != name:
                # Preserve the exact evidence once, even across both interpreter runs.
                continue
            elif (out / rel).exists():
                bytes_at(out / rel, code)
            else:
                copy(out, rel, binary)
    copy(out, "logs.json", encode(extras))
    bytes_at(
        root / "intake01.diff", listing((synthetic / "PATCH.sha256").read_bytes())["treatment.diff"]
    )
    check(
        (root / "SOURCE.sha256").read_bytes() == (synthetic / "SOURCE.sha256").read_bytes(),
        "source list",
    )


def alias(name):
    if name.startswith("replay") and name.endswith(".json"):
        return "truth02.json" if name.startswith("replay02") else "truth01.json"
    if name.startswith(("preflight-", "preflight02-")) and name.endswith(".json"):
        return (
            "independent/adversary.json"
            if name.startswith("preflight02")
            else "independent/preflight.json"
        )
    return name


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
    return decode(read_gzip(folder / ("truth" + study(name)) / (name + ".json.gz"), 16 << 20))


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
    check(
        omitted == {(part, key) for part in ("bodies", "errors") for key in archive[part]}, "body roster"
    )
    for worker, *seals in archive["workers"]:
        directory = f"run/{worker}/"
        for file, h in zip(
            ("samples.jsonl", "stderr", "launch.json", "receipt.json"), seals, strict=True
        ):
            key = directory + file
            check(hashes.get(key, sha(out[key])) == h, "worker commitments")
    check(hashes["plan/plan.json"] == archive["plan"], "profile seal")
    return encode(dict(files=out, original=hashes))


def pack(root, synthetic, independent, out):
    out.mkdir()
    headers(root, synthetic, independent, out)
    indexes, hashes = {}, {}
    for key, names in PROFILES.items():
        matrix = root / ("matrix" + key)
        reg = bytes_at(matrix / "registration.json", PRIVATE[key])
        for step in ("run", "report"):
            bytes_at(matrix / f"{step}.started", PRIVATE[key])
        index = redact(reg, str(root), "registration.json").encode()
        copy(out, f"matrix{key}/registration.json", index)
        indexes[key] = sha(index)
        for name in names:
            raw = package(matrix / name, answers(out, name), str(root))
            hashes[name] = sha(raw)
            with (out / (name + ".json.gz")).open("xb") as f:
                with gzip.GzipFile(
                    filename="", mode="wb", fileobj=f, mtime=0, compresslevel=6
                ) as stream:
                    stream.write(raw)
    check(indexes == INDEX and hashes == REDACTED, "unexpected public projection")
    integrity(out)


def integrity(folder=DATA):
    extras = decode((folder / "logs.json").read_bytes())
    used = set()
    private_paths = {f"matrix{k}/registration.json": pin for k, pin in PRIVATE.items()}
    for original, h in ROOTS.items():
        path = folder / original
        for name, digest in listing(bytes_at(path, h)).items():
            if name in private_paths:
                check(digest == private_paths[name], "original index pin")
            elif name.endswith((".log", ".err", ".rc")):
                check(digest == sha(extras[name]), "auxiliary record")
                used.add(name)
            else:
                bytes_at(path.parent / alias(name), digest)
    check(used == extras.keys(), "unbound logs")
    reports = {}
    for key, names in PROFILES.items():
        matrix = folder / ("matrix" + key)
        index = decode(bytes_at(matrix / "registration.json", INDEX[key]))
        check(index["kit"] == ROOTS["synthetic/SHA256SUMS"], "producer")
        report = decode((matrix / "report.json").read_bytes())
        check(
            report["seal"] == PRIVATE[key] and report["uniform_recorded_host"] is True, "original matrix"
        )
        check(tuple(r["name"] for r in report["profiles"]) == names, "report roster")
        reports.update({p["name"]: p for p in report["profiles"]})
    return reports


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
