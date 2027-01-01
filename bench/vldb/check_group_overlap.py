"""Validate grouped-answer observations and recompute strict throughput."""
import csv
import hashlib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "results"
DATA = ROOT / "embedded-star-groups-03"


def read(path):
    with path.open() as file:
        return list(csv.DictReader(file, delimiter="\t"))


def verify(stage, panels, reference):
    grouped = defaultdict(list)
    seen = set()
    for row in read(DATA / (stage + ".tsv")):
        panel, mode, key = row["panel"], row["mode"], row["key"]
        strategy = mode.split("-")[1]
        tag = (panel, strategy, key, int(row["trial"]))
        if tag in seen or key not in reference or int(row["peak"]) > 1 << 20:
            raise ValueError(tag)
        seen.add(tag)
        ns = int(row["ns"])
        if ns <= 0 or int(row["spill"]) or mode != f"{'audit' if panel == 'audit' else 'decode'}-{strategy}-1024":
            raise ValueError(tag)
        if row["answer"] == "-":
            if panel == "audit" or row["state"] != "timeout":
                raise ValueError(tag)
        else:
            expected = reference[key]
            status = "late" if panel != "audit" and ns > 2_000_000_000 else "ok"
            if (row["answer"] != expected or row["rows"] != expected.split(":")[0]
                    or row["state"] != status):
                raise ValueError(tag)
        grouped[panel, strategy].append(row)

    expected_tags = set()
    for panel, (modes, names, repeats) in panels.items():
        wanted = set(reference) if not names else {"multiple_bgps/" + k for k in names.split()}
        for mode in modes.split():
            expected_tags.update((panel, mode, k, t) for k in wanted for t in range(repeats))
            sample = grouped[panel, mode]
            rss, = {int(r["rss"]) for r in sample}
            ok = sum(r["state"] == "ok" for r in sample)
            seconds = sum(int(r["ns"]) for r in sample) / 1e9
            print(stage, panel, mode, f"{ok}/{len(sample)}", round(ok / seconds, 3),
                  round(rss / 2**20, 2), max(int(r["peak"]) for r in sample))
    if seen != expected_tags:
        raise ValueError(seen ^ expected_tags)


def main():
    for line in (DATA / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((DATA / name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    reference = {
        r["key"]: ":".join(r[k] for k in ("groups", "total", "sha256"))
        for r in read(ROOT / "embedded-star-groups-02" / "window1642.tsv")
        if r["panel"] == "audit" and r["state"] == "ok"
    }
    if len(reference) != 29:
        raise ValueError("missing reference")
    direction = read(DATA / "direction.tsv")
    if [r["mode"] for r in direction] != ["off", "role"] or any(
        r["answer"] != reference["multiple_bgps/357"] for r in direction
    ):
        raise ValueError("direction diagnostic")
    verify("memo1643", {"memo": ("1024 4096", "126 151 168", 4)}, reference)
    verify("pipe1644", {
        "audit": ("on", "", 1), "full": ("off on", "", 1),
        "cross": ("on off", "126 168 151 355 137", 3),
    }, reference)
    verify("lazy1645", {
        "audit": ("lazy", "", 1), "full": ("off on lazy", "", 1),
        "cross": ("lazy on off", "126 168 210 216 280 286 371", 3),
    }, reference)
    verify("pivot1646", {
        "audit": ("chunk", "", 1), "full": ("off fused chunk", "", 1),
        "cross": ("chunk fused off", "357 151 435", 3),
        "repeat": ("chunk fused off", "126 168 280 371 486", 3),
        "paths": ("cursor word64 burst", "357", 3),
        "guard": ("cursor burst near", "357", 3),
    }, reference)


if __name__ == "__main__":
    main()
