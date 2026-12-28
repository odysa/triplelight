"""Project this 48-build panel to path-free, machine-checkable records."""
import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(p):
    with p.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def dump(path, value):
    with path.open("x", encoding="ascii") as file:
        json.dump(value, file, indent=2, sort_keys=True, allow_nan=False)
        file.write("\n")


def project(run, seal, out):
    manifest = run / "SHA256SUMS"
    need(digest(manifest) == seal, "wrong input seal")
    paths = sorted(file for file in run.rglob("*") if file.is_file() and file != manifest)
    need(not any(p.is_symlink() for p in run.rglob("*")), "unexpected link")
    expected = "".join(f"{digest(p)}  {p.relative_to(run)}\n" for p in paths)
    need(manifest.read_text() == expected, "private evidence changed")
    out.mkdir()
    meta = json.loads((run / "protocol.json").read_bytes())
    jobs = json.loads((run / "results.json").read_bytes())
    need(len(jobs) == len(meta["schedule"]) == 48, "incomplete panel")
    assets = {k: [meta["assets"][k]["bytes"], meta["assets"][k]["sha256"]]
              for k in ("input", "gold", "new", "old")}
    facts = {"assets": assets, "collector": meta["worker"], "input_seal": seal,
             "plan": digest(run / "protocol.json"), "sampling_s": meta["sample_seconds"],
             "deadline_s": meta["deadline_seconds"], "rows": meta["triples"]}
    dump(out / "registration.json", facts)
    with (out / "samples.tsv.gz").open("xb") as raw, \
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as samples:
        samples.write(b"sequence\trelative_ns\tlogical_B\tother_B\tallocated_B\n")
        for i, data in enumerate(jobs):
            need(meta["schedule"][i].items() <= data.items(), "plan mismatch")
            if data["status"] == "unissued":
                continue
            cell = run / "cells" / f"{i:02}"
            record = cell / "record.json"
            need(json.loads(record.read_bytes()) == data, "record mismatch")
            need(set(data) == set("sequence arm workers block wall_ns exit stops samples "
                                  "workspace_B non_image_B allocated_B rss_B process_seconds files "
                                  "verify_exit verified source_match status".split()), "unknown field")
            need(set(data["stops"]) <= {"disk_reserve", "timeout"}, "inspect sampler error")
            data["artifacts"] = {name: digest(cell / name) for name in (
                "record.json", "hashes", "build.err", "build.log", "verification", "samples.tsv"
            ) if (cell / name).is_file()}
            with (cell / "samples.tsv").open(newline="") as stream:
                reader = csv.reader(stream, delimiter="\t")
                need(next(reader) == "relative_ns logical_B other_B allocated_B free_B".split(),
                     "sample schema")
                for sample in reader:
                    nums = list(map(int, sample))
                    need(len(nums) == 5, "sample width")
                    samples.write(("\t".join(map(str, [i, *nums[:4]])) + "\n").encode())
    dump(out / "jobs.json", jobs)


if __name__ == "__main__":
    project(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
