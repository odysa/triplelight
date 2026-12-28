"""Private projection of a reconciled campaign. Launch AFTER independent replay."""

import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from replay import CENSUS, SCORE, require, score, validate, wire


def pinned(path, digest):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, "input digest")
    return data


def inventory(raw):
    members = {}
    for path in raw.rglob("*"):
        key = path.relative_to(raw).as_posix()
        require(not path.is_symlink(), "link in packet")
        if key == "INDEX" or key.startswith("scratch/") or path.is_dir():
            continue
        with path.open("rb") as stream:
            members[key] = hashlib.file_digest(stream, "sha256").hexdigest()
    return members


def project(raw, reference, original):
    ref = pinned(
        reference, "c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504"
    )
    src = json.loads(pinned(original, SCORE))
    reg = json.loads(
        pinned(
            raw / "registration.json",
            "f1b9547563677333f632f80092c53d664294c19aa1c74343d981278398aae829",
        )
    )
    index = json.loads(
        pinned(
            raw / "INDEX",
            "6cf82bb9c1ee2c47a36066200e34d2579d8b669f456d662837e70fb5dc4368e8",
        )
    )
    require(inventory(raw) == index, "inventory")
    require(src["replay"]["status"] == "complete", "private evidence mismatch")
    require(
        not src["replay"]["nonzero_sessions"]
        and not src["replay"]["cross_phase"]
        and not src["replay"]["disputes"],
        "private evidence mismatch",
    )

    def rows(d):
        return [json.loads(r) for r in d.read_bytes().splitlines()]

    cases = [r["case"] for r in rows(raw / "full-M-ids/samples.jsonl")]
    indices = {q: i for i, q in enumerate(cases, 1)}
    require(len(indices) == len(cases) == 2658, "private evidence mismatch")
    basis = json.loads(ref)["answers"]

    def answer(r):
        if r["status"] != "ok":
            require(
                r["reference"] == "incomplete" and "typed" not in r,
                "private evidence mismatch",
            )
            return None
        q = r["case"]
        require(
            r["typed"] == seen.setdefault(q, r["typed"]), "private evidence mismatch"
        )
        require(
            r.get("blank_nodes", 0) == blank.setdefault(q, r.get("blank_nodes", 0)),
            "private evidence mismatch",
        )
        expected = basis.get(q)
        if expected is None:
            require(r["reference"] == "unverified", "private evidence mismatch")
        else:
            require(
                r["reference"] == "match" and r["typed"] == expected,
                "private evidence mismatch",
            )
        return r["typed"][0]

    seen, blank = {}, {}

    def reduced(job):
        folder = raw / job["name"]
        summary = src["replay"]["sessions"][job["name"]]
        timed = job["phase"] != "diagnostic"
        records = []
        for r in rows(folder / "samples.jsonl"):
            mode = job["mode"]
            require(r["mode"] == mode, "private evidence mismatch")
            row = [
                indices[r["case"]],
                r["status"],
                r["reference"],
                answer(r),
                r.get("blank_nodes", 0),
            ]
            if timed:
                row += [
                    r.get(mode + "_ns"),
                    r["wall_ns"],
                    r.get("bytes"),
                    r.get("id_rows", r.get("observed_rows")),
                ]
            else:
                require(
                    not any(
                        x.get("axis") == "chain" for x in r["trace"].get("physical", [])
                    ),
                    "private evidence mismatch",
                )
                row += [[[x["reason"], x["events"]] for x in r["trace"]["batches"]]]
            records.append(row)
        require(
            len(records) == job["assigned"] and summary["stderr_bytes"] == 0,
            "private evidence mismatch",
        )
        workers = rows(folder / "cgroups.jsonl")
        require(len(workers) == summary["segments"], "private evidence mismatch")
        require(
            max(w["final"]["peak_bytes"] for w in workers) == summary["leaf_peak"],
            "private evidence mismatch",
        )
        result = dict(
            name=job["name"],
            samples=records,
            window=[
                summary[k]
                for k in ("driver_ns", "outer_ns", "region_ns", "segments", "leaf_peak")
            ],
        )
        if job["phase"] == "full":
            result.update(
                service={
                    k: src["service"][job["name"]][k]
                    for k in ("reasons", "worker_events", "peak_by_segment")
                }
            )
        return result

    panel = [reduced(job) for job in reg["schedule"]]
    require(len(seen) == 1252, "private evidence mismatch")
    print("rows", sum(len(x["samples"]) for x in panel), len(seen))
    pub = dict(
        schema="wd-crj-1",
        index=src["index"],
        registration=src["protocol"],
        census=src["census"],
        series=panel,
        disclosure=src["replay"]["disclosure"],
        builds=reg["profile"]["workers"],
        sources=reg["profile"]["source"]["revs"],
        limits=reg["limits"],
        rayon=reg["rayon"],
        sizes=reg["sizes"],
        reference_rows={str(indices[k]): v[0] for k, v in basis.items()},
    )
    census = pinned(HERE / "cases.tsv", CENSUS)
    records = list(csv.DictReader(census.decode().splitlines(), delimiter="\t"))
    require(cases == [row["case"] for row in records], "projected roster order")
    validate(pub, records)
    require(wire(score(pub, records)) == wire(src), "projected score")
    return wire(pub)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit("project.py RAW REFERENCES ORIGINAL_SCORE NEW_ARCHIVE")
    payload = project(*map(Path, sys.argv[1:4]))
    with Path(sys.argv[4]).open("xb") as stream:
        with gzip.GzipFile(
            filename="", fileobj=stream, mode="wb", mtime=0, compresslevel=9
        ) as compressed:
            compressed.write(payload)
    print("wire", hashlib.sha256(payload).hexdigest(), len(payload))
