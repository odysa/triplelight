"""Recreate the public, path-free receipt archive from a trusted private campaign."""
import csv
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

SEALS = dict(
    mini="0d0902d59f597f08c3e017ac8fb8a7487f396e3c6bdfbd0e170fb0b8f997fefb",
    freeze="05a9eb9ad2fed69652b7ad5c7a52e0c43fc568100cc9a1a61eceedcb481d99bd",
    trace="d283f0e69d373bd421df4dd5d4b7a0cffd8357f0e72421311808857ab884e0d0",
    time="e2d3a2c9ee3a83fc4af174a6a72ccf5d2faa57469d2dce1638fdb7bff3ccec22",
    stages="6ffba69ea1a57a7a6bddc826b01b848f3040d4f66460457dde315e311dcf8110",
)
PRIOR = "cbbc96f0c738fce7115903edcdd8f0e7a0945138ab2b373425c361ca75138930"


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(data):
    return sha256(data).hexdigest()


def packed(data):
    target = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=target, mode="wb", compresslevel=5, mtime=0) as stream:
        stream.write(data)
    return target.getvalue()


def write(file, data):
    with file.open("xb") as stream:
        stream.write(data)


def extract(base, prior, destination):
    previous = prior.read_bytes()
    need(sha(previous) == PRIOR, "previous packed manifest")
    destination.mkdir(mode=0o700)
    write(destination/"prior.sha256", previous)
    for stage, pin in SEALS.items():
        source = base/stage
        manifest = (source/"EVIDENCE.sha256").read_bytes()
        need(sha(manifest) == pin, stage+" evidence")
        files = {line[66:]: line[:64] for line in manifest.decode("ascii").splitlines()}
        need({p.name for p in source.iterdir()} == files.keys() | {"EVIDENCE.sha256"}, "roster")
        out = destination/stage
        out.mkdir()
        write(out/"EVIDENCE.sha256", manifest)

        def load(name):
            file = source/name
            need(file.is_file() and not file.is_symlink(), name)
            data = file.read_bytes()
            need(sha(data) == files[name], name+" hash")
            return data

        def tab(name):
            data = load(name+".tsv")
            need(data.isascii() and b',' not in data and b'"' not in data and b'\r' not in data, name)
            return data.replace(b'\t', b',')

        for name in files:
            load(name)
        for tag in ("registration.json", "report.json", "host.json"):
            write(out/tag, load(tag))
        reg = json.loads(load("registration.json"))
        if stage == "freeze":
            for tag in ("truth", "plan"):
                write(out/(tag+".csv.gz"), packed(tab(tag)))
            continue
        if stage in ("mini", "trace"):
            write(out/"geometry.csv.gz", packed(tab("geometry")))
        if stage == "mini":
            write(out/"truth.csv.gz", packed(tab("truth")))
        write(out/"losses.csv.gz", packed(tab("losses")))
        rows = []
        header = b''
        rejected = io.StringIO()
        writer = csv.writer(rejected, lineterminator="\n")
        writer.writerow(("label", "exit", "stdout_bytes", "stderr"))
        for job, _, _, _, fault in reg["jobs"]:
            if fault is not None:
                message = load(job+".err").decode("ascii")
                status = json.loads(load(job+".rc"))["status"]
                writer.writerow((job, status, len(load(job+".tsv")), message.removesuffix("\n")))
                continue
            first, *body = tab(job).splitlines(keepends=True)
            need(first == (header or first), "schema")
            header = first
            rows.append((job.encode("ascii"), body))
        if stage == "mini":
            write(out/"refusals.csv", rejected.getvalue().encode("ascii"))
        body = bytearray(b"worker,"+header)
        if stage == "trace":
            for batch in zip(*(records for _, records in rows), strict=True):
                for (job, _), entry in zip(rows, batch, strict=True):
                    body.extend(job+b","+entry)
        else:
            for job, records in rows:
                for entry in records:
                    body.extend(job+b","+entry)
        write(out/"workers.csv.gz", packed(body))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: extract.py CAMPAIGN PRIOR_MANIFEST FRESH_DESTINATION")
    extract(*map(Path, sys.argv[1:]))
