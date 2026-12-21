"""Normalize audited CRJ and three-interface WDBench logs, preserving every full-suite slot."""

from dataclasses import dataclass
import gzip
import io
from pathlib import Path
import re
import sys
import tarfile

from .rescore import BENCH, parse, require

sys.path.insert(0, str(BENCH / "vldb/crj"))

import corpus_pack as crj
import owned_audit
from audit_pack import ordered, uint
from owned_releases import canonical
from prepare import digest


@dataclass(frozen=True)
class Attempt:
    case: str
    outcome: list | str
    rows: int | None
    wall_ns: int
    clock_ns: int | None


def local_install(root, label):
    """The second deployment links the local build instead of installing a transferred copy."""
    source = root.parents[1]
    revision, package = (source / f"{label}.ready").read_text().split()
    script, http, ids = (root / f"{label}.ready").read_text().split()
    require(digest((source / "wd1-install").read_bytes()) == script, "changed installer")
    workers = {"http": http, "ids": ids}
    raw = (source / f"{label}.tar.gz").read_bytes()
    require(digest(raw) == package, "changed build package")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for mode, name in (("http", "triplelight"), ("ids", "wdbench-ids")):
            entries = [e for e in archive if e.name == f"{label}/{name}"]
            require(len(entries) == 1 and entries[0].isfile()
                    and digest(archive.extractfile(entries[0]).read()) == workers[mode], "changed local worker")
    return dict(source=revision, package_sha256=package, workers=workers)


def crj_run(path, tag, raw):
    suite, _, mode, policy = crj.identity(tag)
    require(suite == "full", "partial suite")
    if raw:
        install = local_install if path.parent.name == "wd1" else crj.build
        record = crj.pack(path.parent, tag, installation=install)
    else:
        record = parse(gzip.decompress(path.read_bytes()))
        crj.validate(record, tag)
    worker = record["evidence"]["modes"][mode]
    counts = record["counts"][mode]["row_counts"]
    clocks = record["clocks"][mode]
    attempts = [Attempt(k, v, n, *clocks[k]) for (k, v), n in zip(worker["outcomes"].items(), counts, strict=True)]
    return dict(protocol=record["format"], mode=mode, policy=policy, diagnostic=policy == "observe",
                settings=record["flags"], archive_sha256=record["archive_sha256"],
                boot_sha256=record["boot_sha256"], revision=record["build"]["source"],
                binary_sha256=worker["worker_sha256"]), attempts


def transfer(path, job):
    """Bind all extracted files to the exact verified archive. Never unpack a member."""
    tag = path.stem
    body = path.with_suffix(".tar.gz").read_bytes()
    signature = digest(body)
    require(path.read_bytes() == (signature + "\n").encode(), "transfer digest")
    hashes = job["complete"]["sha256"] | {"complete.json": digest((path.parent / tag / "complete.json").read_bytes())}
    unseen = {f"{tag}/{name}": value for name, value in hashes.items()}
    directories = {str(Path(name).parent) for name in unseen}
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as archive:
        for entry in archive:
            if entry.isdir() and entry.name in directories:
                directories.remove(entry.name)
                continue
            require(entry.isfile() and entry.name in unseen
                    and digest(archive.extractfile(entry).read()) == unseen.pop(entry.name), "unexpected member")
    require(not unseen, "incomplete transfer")
    return signature


def deployment(root, manifest):
    if "panel" in manifest:
        panel = manifest["panel"]
        binding = (root / "binding").read_bytes()
        require(root.name == "wdrel-" + digest(binding)[:24], "wrong deployment directory")
        contract = (root / "contract").read_text().split()
        require(contract == binding.decode().split()[:3] ==
                [manifest["driver"], panel["releases_sha256"], panel["settings_sha256"]], "deployment changed")
    else:
        _, _, revision, driver, http, ids, owned, _ = (root / "owned1.ready").read_text().split()
        binary = {"ids": ids, "http": http, "owned": owned}[manifest["mode"]]
        require((revision, driver, binary) == (manifest["revision"], manifest["driver"], manifest["binary_sha256"]),
                "installed worker changed")


def completed_size(mode, row, cap):
    if row["status"] == "ok":
        return row["typed"][0]
    if mode == "http" or row.get("aborted") or row["status"] not in (
            "unsupported_bnode", "oversized_bytes", "oversized_rows"):
        return None
    n = row["id_rows" if mode == "ids" else "owned_rows"]
    require(uint(n, 1) and (n > cap) == (row["status"] == "oversized_rows")
            and ("bytes" in row) == (row["status"] == "unsupported_bnode"), "embedded count")
    return n


def owned_run(path, tag, raw):
    job = owned_audit.load(path.parent / tag if raw else path)
    m = job["manifest"]
    mode, policy = m["mode"], m["policy"]
    require(m["suite"] == "full" and m["schedule"] == [policy] and m["repeats"] == 1
            and tag == ("" if "panel" in m else "owned1-") + f"full-{mode}-{policy}", "wrong worker or schedule")
    info = dict(protocol=m["format"], mode=mode, policy=policy, diagnostic=False,
                driver=m["driver"], settings=m["settings"][policy], boot_sha256=m["boot_sha256"],
                job_sha256=digest(canonical(job)))
    if raw:
        info["archive_sha256"] = transfer(path, job)
        deployment(path.parent, m)
    if "panel" in m:
        panel = m["panel"]
        worker = panel["releases"][policy]
        info.update(revision=worker["revision"], binary_sha256=worker["workers"][mode]["binary_sha256"],
                    releases_sha256=panel["releases_sha256"], settings_sha256=panel["settings_sha256"])
    else:
        info.update(revision=m["revision"], binary_sha256=m["binary_sha256"])
    attempts = [Attempt(row["case"], row.get("typed", row["status"]), completed_size(mode, row, m["limits"]["max_rows"]),
                        row["wall_ns"], row[mode + "_ns"] if row["status"] == "ok" else None)
                for row in job["samples"]]
    return info, attempts


def candidates(root, raw):
    """At most one source per job. A raw archive needs its transfer marker."""
    suffix = ".verified" if raw else ".json.gz"
    for folder in (root / "crj", root / "wd1") if raw else (root,):
        for path in sorted(folder.glob(f"*full-*{suffix}")):
            tag = path.name.removesuffix(suffix)
            if tag.startswith(("full-crj", "full-fresh1-")):
                yield path, tag, crj_run
            elif tag.startswith("owned1-full-"):
                yield path, tag, owned_run
    base = root / "wd1" if raw else root
    for path in sorted(base.glob(f"wdrel-*/full-*{suffix}")):
        require(re.fullmatch(r"wdrel-[a-f0-9]{24}", path.parent.name), "wrong deployment name")
        yield path, path.name.removesuffix(suffix), owned_run


def runs(root: Path, raw):
    order = [c.key for c in ordered("full")]
    seen = set()
    for path, tag, read in candidates(root, raw):
        name = (path.parent / tag).relative_to(root).as_posix()
        info, attempts = read(path, tag, raw)
        identity = info.get("job_sha256") or info["archive_sha256"]
        require(identity not in seen, "duplicate full run")
        seen.add(identity)
        require(len(attempts) == 2658 and [a.case for a in attempts] == order, "incomplete or reordered suite")
        yield name, info, attempts
    require(seen, "no complete full logs found")
