"""Admit a closed source and metadata package. Restore originals only in a fresh tree."""

import json
import sys
from hashlib import sha256
from pathlib import Path

from account import compact, need

HERE = Path(__file__).resolve().parent
DATA = HERE / "evidence"
KIT = "87906d305dccda4917c11baefabd4c57fe231471a845594e3842f92c83bcc1e8"
RECEIPT = "882c9174280bc3d816e07207d00d2ee0de41c6657defa4039ae866fe6253868a"
CONTROL = "440523bad3a7cab2fc3a26f5c468ecd369014d6cc16a128e76b5003ff378ed85"
DETAIL = "68b46bb4d0d9ae11896559146a35369fde19ff8aec322b1f45388e5eed471a09"
BASE_COST = "d143430647920b99551493a6703df1f3299582c1b4461e6d9acd5be872340c10"
ROOT_FILES = "README.md account.py audit.py holder.py release.py tables.py tests.py verify.sh".split()
RESULTS = "build.json paired.tsv receipt.json regions.tsv registration.json summary.tsv".split()


def digest(data):
    return sha256(data).hexdigest()


def load(path, pin=None, limit=2 << 20):
    need(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
        "missing or invalid " + path.name,
    )
    raw = path.read_bytes()
    need(
        len(raw) <= limit and (pin is None or digest(raw) == pin), "digest " + path.name
    )
    return raw


def pins(folder, pin=None):
    raw = load(folder / "SHA256SUMS", pin, 8192)
    entries = {}
    for line in raw.decode("ascii").splitlines():
        h, name = line.split("  ")
        need(
            len(h) == 64
            and h == bytes.fromhex(h).hex()
            and name not in entries
            and not Path(name).is_absolute()
            and ".." not in Path(name).parts,
            "manifest",
        )
        entries[name] = h
    return entries


def archive():
    source = HERE / "archive"
    historical = {"labels/SHA256SUMS": load(source / "SHA256SUMS", KIT)}
    names = {"archive/SHA256SUMS", *ROOT_FILES}
    names.update("evidence/" + n for n in [*RESULTS, "charge.tsv", "contrasts.tsv"])
    for name, h in pins(source, KIT).items():
        path = source / (name + ".in" if name in ("README.md", "verify.sh") else name)
        names.add(path.relative_to(HERE).as_posix())
        historical["labels/" + name] = load(path, h)
    inventory = pins(HERE)
    need(names == set(inventory), "package roster")
    size = (HERE / "SHA256SUMS").stat().st_size
    for folder in (HERE, source, source / "evidence", DATA):
        for path in folder.iterdir():
            if path in (source, source / "evidence", DATA):
                need(path.is_dir() and not path.is_symlink(), "release directory")
                continue
            if path == HERE / "SHA256SUMS":
                continue
            rel = path.relative_to(HERE).as_posix()
            need(rel in names, "unlisted file")
            names.remove(rel)
            size += len(load(path, inventory[rel], 1 << 20))
    need(not names and size <= 1 << 20, "package extent")
    return historical


def receipts(folder):
    obj = json.loads(load(folder / "receipt.json", RECEIPT))
    other = {
        n: load(folder / n, obj["hashes"][n]) for n in RESULTS if n != "receipt.json"
    }
    need(
        set(obj["hashes"]) == set(other) | {"grid.bin", "ledger.jsonl"},
        "receipt roster",
    )
    return obj, other


def base(args, files, registration):
    """Reuse the prior verifier's projection and exact scheduled control inputs."""
    probes = args.probes.resolve()
    sys.path.insert(0, str(probes))
    import bundle
    import projection
    import replay

    bundle.verify_package()
    need(
        bundle.RECEIPT == CONTROL == registration["control"]
        and registration["kit"] == KIT,
        "prior inventory",
    )
    prior, panel, restored = bundle.historical(
        args.source.resolve(), args.results.resolve()
    )
    need(registration["inputs"] == prior["inputs"], "unexpected source")
    calc = bundle.schedule
    plan = calc.plans(calc.COARSE / "plan.tsv", calc.PLAN)
    costs = load(probes / "evidence/costs.tsv", BASE_COST)
    frames = projection.parse(costs, panel, calc.points)
    replay.verify_projection(prior, frames)
    for name, raw in restored.items():
        files[name.replace("probes/", "accessmatrix1087/", 1)] = raw
    base_raw = None
    if args.control:
        seal = args.control_seal or CONTROL
        replay.holder(args.control, seal, prior, panel, costs)
        base_raw = load(args.control / "ledger.jsonl", prior["hashes"]["ledger.jsonl"])
        if args.stage:
            # Restore a view of the signed historical control, never replacing the
            # recorded registration or native-output receipt of a fresh rerun.
            for name, h in prior["hashes"].items():
                files["control/" + name] = load(args.control / name, h)
            files["control/registration.json"] = load(
                probes / "evidence/registration.json", prior["registration"]
            )
            files["control/receipt.json"] = load(
                probes / "evidence/receipt.json", CONTROL
            )
            files["control-view.json"] = (
                compact(
                    dict(
                        source=seal,
                        reference=CONTROL,
                        restored_files=sorted(prior["hashes"]),
                    )
                )
                + "\n"
            ).encode()
    return frames, calc.points, plan, base_raw


def stage(args, files):
    out = args.stage
    for old in (
        HERE,
        args.probes,
        args.source,
        args.results,
        args.control,
        args.holder,
    ):
        if old is not None:
            need(
                not out.resolve().is_relative_to(old.resolve()), "stage outside inputs"
            )
    out.mkdir(mode=0o700)
    for name, data in files.items():
        dst = out / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("xb") as target:
            target.write(data)
        need(dst.read_bytes() == data, "restore mismatch")
    for name in ("labels/verify.sh", "accessmatrix1087/verify.sh"):
        (out / name).chmod(0o700)
