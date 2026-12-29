"""Optional joins to the original offline study packets, using public records only."""

import gzip
import json
from pathlib import Path

from overlay import digest, need

PROGRAMS = {"ids": "wdbench-ids", "http": "triplelight"}


def pinned(path, h):
    raw = path.read_bytes()
    need(digest(raw) == h, "pin mismatch for " + path.name)
    return raw


def index(raw):
    entries = [line.split("  ", 1) for line in raw.decode().splitlines()]
    out = {p.removeprefix("./"): h for h, p in entries}
    need(len(out) == len(entries), "duplicate inventory path")
    return out


def release(raw, study):
    need(digest(raw) == study["release"], "Mac release seal")
    pins = index(raw)
    for slot, role in (("stock", "base"), ("patch", "patch")):
        for api, name in PROGRAMS.items():
            need(pins[f"{role}/release/{name}"] == study["builds"][slot][api], "program digest")


def original(root, study, trees):
    focus = (root / "strictkit/SOURCE.sha256").read_bytes()
    for panel, item in study["registrations"].items():
        with gzip.open(root / "captures" / panel / "observations.json.gz", "rb") as handle:
            raw = handle.read(13 << 20)
        need(len(raw) < 13 << 20, "capture limit")
        files = json.loads(raw)["files"]
        reg = files["registration.sha"].encode()
        kit = files["registration/kit.sha"].encode()
        need(digest(reg) == item["registration"] and digest(kit) == item["kit"], "old registration")
        need(index(reg)["release.sha"] == study["release"] and index(reg)["kit.sha"] == digest(kit),
             "old release and kit")
        need(index(kit)["SOURCE.sha256"] == digest(focus), "old source subset")
        release(files["registration/release.sha"].encode(), study)
    pins = index(focus)
    overlap = pins.keys() & trees["real"].keys()
    need(len(overlap) == (16 if "Cargo.lock" in trees["stock"] else 3), "historical subset coverage")
    need(all(digest(trees["real"][p]) == pins[p] for p in overlap), "historical source focus")


def receipt(entries, h):
    raw = "".join(f"{v}  {k}\n" for k, v in entries).encode()
    need(digest(raw) == h, "Linux receipt commitment")
    return index(raw)


def bind(spec, ledger, sources, trees):
    key, arg = spec.split("=", 1)
    need(arg and key in ledger["studies"], "expected study=directory")
    root = Path(arg)
    study = ledger["studies"][key]
    variant = sources["variants"][study["variant"]]
    if key == "original":
        original(root, study, trees)
        return
    if key == "real":
        data = json.loads((root / "evidence.json").read_bytes())
        src = data["inputs"]
        need(src["commit"] == sources["base"] and src["archive"] == sources["stock_archive_sha256"]
             and src["patch"] == variant["patch_sha256"]
             and src["manifests"] == {"stock": sources["variants"]["stock"]["source_sha256"],
                                      "patch": variant["source_sha256"]}, "Linux sources")
        compiled = data["compiled"]
        need(data["observations"] == study["observations"] and compiled["sources"] == study["release"]
             and compiled["builds"] == study["builds"], "Linux builds")
        files = receipt(compiled["files"], study["release"])
        for role, pair in study["builds"].items():
            entry = receipt(compiled["receipts"][role], files[role + "/COMPILED"])
            for api, name in PROGRAMS.items():
                need(entry["target/release/" + name] == pair[api], "Linux program")
        return
    folder = root / "evidence"
    if key == "sparse":
        kit, seal = root, study["kit"]
    else:
        kit = folder / ("synthetic" if key == "route" else "synthetic01")
        seal = study["registrations"]["main"]["kit"]
        release_path = "release.sha" if key == "adaptive" else "release01/SHA256SUMS"
        release((folder / release_path).read_bytes(), study)
    kit_files = index(pinned(kit / "SHA256SUMS", seal))
    need(kit_files["SOURCE.sha256"] == variant["overlay_sha256"], "kit source commitment")
    pinned(kit / "SOURCE.sha256", variant["overlay_sha256"])
    if key == "adaptive":
        r = index(pinned(folder / "reg01.sha", study["registrations"]["main"]["registration"]))
        need(r["source.sha"] == variant["overlay_sha256"] and r["kit.sha"] == seal
             and r["release.sha"] == study["release"], "adaptive registration")
        return
    diff = pinned(kit / "PATCH.sha256", kit_files["PATCH.sha256"])
    need(diff == (variant["patch_sha256"] + "  treatment.diff\n").encode(), "kit patch")
    for label, item in study.get("registrations", {}).items():
        sub = {"main": "matrix01", "adversary": "matrix02"}[label] if key == "route" else ""
        plan = json.loads(pinned(folder / sub / "registration.json", item["published_registration"]))
        slots = {s: {a: e["sha"] for a, e in v.items()} for s, v in plan["binaries"].items()}
        need(slots == study["builds"] and plan["kit"] == seal and len(plan["profiles"]) == item["profiles"]
             and plan["assigned"] == item["calls"], "matrix program assignment")
