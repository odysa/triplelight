"""Source identity and public dependencies for the paired access experiment."""

import json
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "archive"))
import schedule

from projection import IMAGES, need

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "archive"
EVIDENCE = HERE / "evidence"
RECEIPT = "440523bad3a7cab2fc3a26f5c468ecd369014d6cc16a128e76b5003ff378ed85"
KIT = "d6991f9929974c7b999abc0348fbe2cb1163d6b341a13b91b06239c496fc8fdb"
CORE = "d62bab4206cbf2f21fbc457e77f9dd97784c6acf82ea6228f161e9ee2650fa88"
ARCHIVED = "README.md.in SHA256SUMS columns.py probes.py report.py sanity.py schedule.py source.py study.py verify.sh.in".split()
TABLES = "by_frame.tsv contrasts.tsv costs.tsv footprints.tsv receipt.json regions.tsv registration.json".split()
SCRIPTS = (
    "README.md bundle.py projection.py replay.py tests.py totals.py verify.sh".split()
)


def digest(data):
    return sha256(data).hexdigest()


def load(path, pin=None, limit=2 << 20):
    need(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
        "missing, linked or oversized " + path.name,
    )
    data = path.read_bytes()
    need(
        len(data) <= limit and (pin is None or digest(data) == pin),
        "digest " + path.name,
    )
    return data


def manifest(folder, pin):
    raw = load(folder / "SHA256SUMS", pin, 8192)
    files = {}
    for line in raw.decode("ascii").splitlines():
        h, name = line.split("  ")
        need(
            name not in files
            and len(h) == 64
            and bytes.fromhex(h).hex() == h
            and ".." not in Path(name).parts
            and not Path(name).is_absolute(),
            "manifest",
        )
        files[name] = h
    return files


def verify_package():
    names = set(SCRIPTS)
    names.update("archive/" + n for n in ARCHIVED)
    names.update("evidence/" + n for n in TABLES)
    declared = manifest(HERE, None)
    need(set(declared) == names, "distribution roster")
    size = (HERE / "SHA256SUMS").stat().st_size
    for folder in (HERE, ARCHIVE, EVIDENCE):
        for path in folder.iterdir():
            if path in (ARCHIVE, EVIDENCE):
                need(path.is_dir() and not path.is_symlink(), "package directory")
                continue
            if path == HERE / "SHA256SUMS":
                continue
            name = path.relative_to(HERE).as_posix()
            need(name in names, "unregistered entry")
            names.remove(name)
            size += len(load(path, declared[name], 512 << 10))
    need(not names and size <= 512 << 10, "package size or closure")


def historical(tools, results):
    """Anchor only the unchanged source and ordered commitments in the siblings."""
    raw = load(EVIDENCE / "receipt.json", RECEIPT)
    receipt = json.loads(raw)
    registration = json.loads(
        load(EVIDENCE / "registration.json", receipt["registration"])
    )
    need(
        registration == {k: receipt[k] for k in ("kit", "access", "inputs", "tiny")}
        and not registration["tiny"]
        and registration["kit"] == KIT
        and registration["access"] == schedule.ACCESS,
        "probe registration",
    )
    public = results / "evidence"
    inputs = registration["inputs"]
    proof = json.loads(load(public / "verified.json", inputs["verified"], 65536))
    ref = json.loads(
        load(public / "registration.json", proof["hashes"]["registration.json"], 65536)
    )
    need(
        ref["package"] == CORE
        and ref["plan"] == inputs["plan"] == schedule.PLAN
        and inputs["panel"] == schedule.PANEL,
        "wire identity",
    )
    need(
        proof["image_sha256"] == inputs["coarse"]
        and proof["bytes"] == inputs["coarse_bytes"] == IMAGES["coarse"]
        and ref["expected"]["image"] == inputs["seg"]
        and ref["expected"]["bytes"] == inputs["seg_bytes"] == IMAGES["seg"],
        "acquired images",
    )
    for name in ("orders.json", "streams.tsv"):
        pin = proof["hashes"][name]
        need(pin == inputs[name.split(".")[0]], "ordered commitments")
        data = load(public / name, pin)
        if name == "orders.json":
            order = json.loads(data)
            need(
                order == proof["orders"]
                and all(
                    order[k] == ref["expected"][k]
                    for k in ("PSO", "POS", "predicates", "rows")
                ),
                "order divergence",
            )
    core = tools / "core"
    need(manifest(core, CORE)["plan.tsv"] == schedule.PLAN, "acquisition plan")
    schedule.COARSE = core
    panel = schedule.sample()
    need(len(panel) == 62 and sum(r["n"] for r in panel) == 704455475, "frame roster")
    files = {"probes/SHA256SUMS": load(ARCHIVE / "SHA256SUMS", KIT)}
    for name, pin in manifest(ARCHIVE, KIT).items():
        if name == "panel.tsv":
            data = schedule.encode(panel)
        elif name == "mini.tsv":
            data = load(core / "tiny/plan.tsv", schedule.MINI_PLAN)
        else:
            data = load(
                ARCHIVE / (name + ".in" if name in ("README.md", "verify.sh") else name)
            )
        need(digest(data) == pin, "historical file " + name)
        files["probes/" + name] = data
    files["coarse1079/plan.tsv"] = load(core / "plan.tsv", schedule.PLAN)
    files["coarse1079/access/SHA256SUMS"] = load(
        core / "access/SHA256SUMS", schedule.ACCESS
    )
    for name, pin in manifest(core / "access", schedule.ACCESS).items():
        files["coarse1079/access/" + name] = load(core / "access" / name, pin)
    # Restore the historical README's reference to the upstream run driver.
    files["coarse1079/SHA256SUMS"] = load(core / "SHA256SUMS", CORE)
    originals = manifest(core, CORE)
    for name in ("driver.py", "run.py"):
        files["coarse1079/" + name] = load(core / name, originals[name])
    return receipt, panel, files


def restore(out, files):
    need(not out.resolve().is_relative_to(HERE), "stage outside the release")
    out.mkdir(mode=0o700)
    for name, data in files.items():
        path = out / name
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as dest:
            dest.write(data)
        need(path.read_bytes() == data, "staging failed")
    (out / "probes/verify.sh").chmod(0o700)
