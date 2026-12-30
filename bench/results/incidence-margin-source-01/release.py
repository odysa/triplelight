"""Check, restore, or recover pinned margin experiment inputs."""
import argparse
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import stat

HERE = Path(__file__).resolve().parent
SEAL = "SHA256SUMS"
WRAPPERS = {"README.md", "release.py", "tests.py"}
MANIFESTS = {
    "marginaudit1262": "bc1a3c902759f07765479389b943cccff161e624dc50ded144cbf90cc1827932",
    "marginreal1264/hist": "d9a338550cffbf441822f097c7f91602459bb137a2cb20d1aa84f9900e510413",
    "marginreal1264/exec": "b8ea8ca936087a8af0074ee98199ffb1b4ada17055171183390aade209c720e5",
}
SCRIPTS = {
    "margin1261/plan.py": "fc28e02da311b682576d87c294d7993cd1714e375ee9f3c2ca75530ffec2e97d",
    "margin1261/execute.py": "19ba6add414c29d607f6687fab344fba46420702f9413e16e41ccf48b9fc2a1e",
    "margin1261/solve.py": "e566c01a0f4c05a9d62e10449c89e5887acb431cc3ff7f9d5e6ad6aa508d61c2",
    "margin1261/tests.py": "2d4cf382b78952362c0f641ec60b8077ecf165684fa7c7b20eb861b7dee47c4d",
    "supporttruth1179/fixture.py": "51ab35c1cdf564500491dc4e48a7b7073b22defd3a835d2c83f913c4111eddb3",
    "supporttruth1179/pack.py": "97395d7553d5504c165e7ff8cee6a6abe96e667e0b3c57dd779f0466c7822bbf",
}
RUST = "aa6a4f49e78a73a2f6a7c66345df2850ebba2fa8769b90a1e58542f6a3a95cfe"
FRAMES = "52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef"
ORACLE = {
    "answers.tsv": "92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58",
    "audit.tsv": "8012902923883ba85ce43f93417cea773c0718fb2e8ee3a22ab4324fce5c4e15",
}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(raw):
    return sha256(raw).hexdigest()


def physical(path):
    need(path.is_absolute() and path == path.resolve(), "physical absolute path required")
    return path


def read(path, limit=16 << 20):
    st = physical(path).lstat()
    need(stat.S_ISREG(st.st_mode) and 0 < st.st_size <= limit, "unexpected file")
    return path.read_bytes()


def inventory(data):
    return "".join(f"{sha(data[k])}  {k}\n" for k in sorted(data)).encode("ascii")


def closed(root, names):
    """Reject extra files and directories without recursively walking unlisted paths."""
    children = {}
    for name in names:
        path = Path(name)
        for parent in path.parents:
            children.setdefault(parent, set()).add(path.parts[len(parent.parts)])
    for parent, expected in children.items():
        folder = physical(root / parent)
        need({p.name for p in folder.iterdir()} == expected, "source inventory")


def claims(blob, pin):
    # Historical manifests have distinct ordering conventions. Pin the original bytes.
    need(sha(blob) == pin, "manifest commitment")
    items = {}
    for line in blob.decode("ascii").splitlines():
        digest, name = line.split("  ")
        need(name not in items and re.fullmatch("[0-9a-f]{64}", digest)
             and all(re.fullmatch("[a-zA-Z0-9_][a-zA-Z0-9_.-]*", p) for p in name.split("/")),
             "source names")
        items[name] = digest
    return items


TEMPLATES = {"marginreal1264/exec/gate.py", "marginreal1264/exec/tests.py"}


def packed(files):
    result = files.copy()
    for key in TEMPLATES:
        raw = result.pop(key)
        need(raw.endswith(b"\n\n"), "historical ending " + key)
        result[key + ".in"] = raw[:-1]
    return result


def sources(root, archive=False):
    files = {}
    for folder, pin in MANIFESTS.items():
        manifest = f"{folder}/{SEAL}"
        files[manifest] = read(root / manifest)
        for name, digest in claims(files[manifest], pin).items():
            key = f"{folder}/{name}"
            if archive and key in TEMPLATES:
                files[key] = read(root / (key + ".in")) + b"\n"
            else:
                files[key] = read(root / key)
            need(sha(files[key]) == digest, key)
    for key, digest in SCRIPTS.items():
        files[key] = read(root / key)
        need(sha(files[key]) == digest, key)
    worker = "marginreal1264/exec/"
    native = claims(files[worker + "SOURCE.sha256"], RUST)
    need({worker + k for k in native} == {k for k in files if k.startswith(worker) and k.endswith(".rs")},
         "native source roster")
    for key, digest in native.items():
        need(sha(files[worker + key]) == digest, key)
    return files


def checked(root=HERE, pin=None):
    seal = read(root / SEAL)
    if pin is not None:
        need(sha(seal) == pin, "external packet commitment")
    original = sources(root, archive=True)
    files = packed(original)
    wrappers = {k: read(root / k) for k in WRAPPERS}
    closed(root, set(files) | WRAPPERS | {SEAL})
    need(seal == inventory(files | wrappers), "outer inventory")
    return original, sha(seal)


def store(folder, records):
    physical(folder)
    need(not folder.is_relative_to(HERE), "output must be outside source")
    folder.mkdir(mode=0o700)
    for name, raw in records.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(raw)
    closed(folder, records)
    for name, raw in records.items():
        need(read(folder / name) == raw, "output drift")


def tsv(*row):
    return ("\t".join(map(str, row)) + "\n").encode("ascii")


def reconstruct(control, frames):
    """Invert HIST's ordinal join. The two detached commitments are checked by recover."""
    rows = BytesIO(control)
    head = "frame n rows cols r_single c_single r_max c_max r_sq c_sq answer"
    need(next(rows, None) == tsv(*head.split()), "HIST control header")
    roster = csv.DictReader(StringIO(frames.decode("ascii")), delimiter="\t")
    answers = bytearray(tsv("predicate", "n", "g", "answer"))
    audit = bytearray(tsv(*"predicate subjects single_in single_out max_in max_out sum_in_sq sum_out_sq stripes".split()))
    previous = -1
    for i, (raw, record) in enumerate(zip(rows, roster, strict=True)):
        p, n, g = (int(record[key]) for key in ("p", "n", "g"))
        need(previous < p and 1 <= g <= n, "predicate roster")
        previous = p
        fields = raw[:-1].split(b"\t")
        need(all(0 < len(x) <= 39 and x.isdigit() for x in fields), "HIST integers")
        values = tuple(map(int, fields))
        ordinal, mass, m, width, rs, cs, rm, cm, rq, cq, answer = values
        need(raw == tsv(*values) and (ordinal, mass, width) == (i, n, g), "HIST ordinal alignment")
        answers.extend(tsv(p, n, g, answer))
        audit.extend(tsv(p, m, cs, rs, cm, rm, cq, rq, 1 + (g - 1) // (24 << 20)))
    return {"answers.tsv": bytes(answers), "audit.tsv": bytes(audit)}


def recover(control, frames):
    need(sha(frames) == FRAMES, "reversible census commitment")
    data = reconstruct(control, frames)
    need({k: sha(v) for k, v in data.items()} == ORACLE, "oracle commitments")
    return data


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "restore", "recover"):
        sub = commands.add_parser(action)
        sub.add_argument("--pin")
        if action == "recover":
            sub.add_argument("control", type=Path)
            sub.add_argument("frames", type=Path)
        if action != "check":
            sub.add_argument("directory", type=Path)
    args = parser.parse_args()
    files, pin = checked(pin=args.pin)
    report = dict(action=args.action, source=pin, originals=len(files))
    if args.action == "restore":
        store(args.directory, files)
    if args.action == "recover":
        store(args.directory, recover(read(args.control), read(args.frames)))
        report.update(recovered=ORACLE)
    print(json.dumps(report, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
