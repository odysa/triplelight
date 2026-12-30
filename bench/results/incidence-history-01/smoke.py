"""Cross-check prepared incidence binaries against the independent numeric comparator."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import struct
import subprocess

ORDERS = ("SPO", "SOP", "PSO", "POS", "OSP", "OPS")
ROW = struct.Struct("<QQQ")


def expect(ok, reason):
    if not ok:
        raise ValueError(reason)


def fixture():
    domain = [0, 1, 2, 63, 255, 256, 65536, 2**32+1, 2**63, 2**64-1]
    shared = [(s,p,o) for i,s in enumerate(domain) for j,p in enumerate(domain)
            for k,o in enumerate(domain) if (i*11 + j*7 + k*3) % 13 < 5]
    # A disjoint range also exercises winner continuation across anchors.
    return sorted(shared + [(1000+i, 0, 2000+i) for i in range(32)])


def wire(rows, order):
    fields = ["SPO".index(x) for x in order]
    permuted = (tuple(row[i] for i in fields) for row in rows)
    return b"".join(ROW.pack(*row) for row in sorted(permuted))


def run(folder, label, args, code=0):
    stdout = folder/(label+".out")
    with stdout.open("xb") as out, (folder/(label+".err")).open("xb") as err:
        result = subprocess.run(args, cwd=folder, encoding="utf-8", stdout=out, stderr=err,
                                timeout=60, env={**os.environ, "TMPDIR": str(folder),
                                                 "RAYON_NUM_THREADS": "1"})
    (folder/(label+".rc")).write_text(str(result.returncode)+"\n")
    expect(result.returncode == code, f"{label} returned {result.returncode}, expected {code}")
    return stdout.read_text().splitlines()


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def check(folder, comparator, binaries, direct):
    folder.mkdir(mode=0o700)
    rows = fixture()
    source = folder/"source.spo"
    source.write_bytes(wire(rows, "SPO"))
    scans = {}
    programs = {f"reader{i}": exe for i,exe in enumerate(binaries, 1)}
    if direct:
        programs["enhanced"] = direct
    hashes = {key: digest(exe) for key,exe in programs.items()}
    hashes["comparator"] = digest(comparator)
    for name, exe in programs.items():
        image = folder/(name+".image")
        run(folder, name+"-build", [exe, "build", "dual-stars", source, image, "auto"])
        scans[name] = [exe, "scan", image]
        if name == "enhanced":
            for mode in ("direct", "radix", "winner"):
                scans[mode] = [exe, "read", mode, image]

    pins = {}
    for order in ORDERS:
        reference = wire(rows, order)
        pins[order] = sha256(reference).hexdigest()
        targets, counters = [], {}
        for name, prefix in scans.items():
            label = name+"-"+order
            target = folder/(label+".bin")
            logs = run(folder, label, [*prefix, order, target])
            fields = dict(x.split("=", 1) for x in logs[-1].split("\t")[1:])
            expect(fields["order"] == order and int(fields["rows"]) == len(rows), "scan receipt")
            if name in ("direct", "radix", "winner"):
                expect(fields["aligned"] == "1", "optimized reader unexpectedly fell back")
                counters[name] = {k:int(fields[k]) for k in ("pushes", "bypass", "moves")}
            targets.append(target)
        if direct:
            pushes = counters["direct"]["pushes"]
            skipped = counters["winner"]["bypass"]
            expect(counters["direct"]["moves"] == 0 and counters["radix"]["pushes"] == pushes
                   and counters["winner"]["pushes"] + skipped == pushes, "queue accounting")
            expect(order.startswith("P") or skipped > 0, "disjoint range never bypassed the queue")
        lines = run(folder, "compare-"+order, [comparator, source, order, *targets])
        expect(len(lines) == len(targets)+1 and lines[0].startswith("reference\torder="+order+"\t")
               and all(row.startswith("ok\t") for row in lines[1:]), "comparator receipt")
        for target in targets:
            expect(target.read_bytes() == reference, f"independent sort disagrees for {target.name}")

    wrong = folder/"corrupt.bin"
    wrong.write_bytes(reference[:-1] + bytes([reference[-1]^1]))
    lines = run(folder, "negative", [comparator, source, order, wrong, targets[0]], 1)
    expect(len(lines) == 3 and lines[1].startswith("failed\t") and lines[2].startswith("ok\t"),
           "comparator failed to distinguish the corrupted stream")
    report = dict(rows=len(rows), streams=len(scans)*len(ORDERS), binaries=hashes,
                  orders=pins, rejected_corruption=True)
    (folder/"checks.json").write_text(json.dumps(report, sort_keys=True, indent=2)+"\n")
    print(f"verified {report['streams']} full streams of {len(rows)} rows and one negative control")


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("output", type=Path)
    cli.add_argument("comparator", type=Path)
    cli.add_argument("reader", type=Path, nargs="+")
    cli.add_argument("--direct", type=Path, help="additional src13 executable with read modes")
    options = cli.parse_args()
    check(options.output.resolve(), options.comparator.resolve(strict=True),
          [p.resolve(strict=True) for p in options.reader],
          options.direct.resolve(strict=True) if options.direct else None)
