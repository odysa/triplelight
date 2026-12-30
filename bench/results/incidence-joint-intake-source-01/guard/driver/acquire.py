"""One serial Mac build. The caller chooses a fresh directory per arm."""
import argparse
import os
from pathlib import Path
import resource
import shutil
import signal
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from proof import (arm, BASE, COARSE, MINIMUM, RECEIPT, VERSION, artifacts, c, digest, evidence, executables,
                   inventory, manifest, need, programs, small, stable)
from meter import clock, flush, phase, save
from audit import analyze, verify_record


def write(path, raw):
    with path.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def seal(record):
    lines = [f"{digest(small(p, 32<<20))}  {p.name}\n" for p in sorted(record.iterdir())]
    raw = "".join(lines).encode("ascii")
    write(record / "SEAL", raw)
    flush(record)
    print("record/SEAL", digest(raw), flush=True)
    return digest(raw)


def validate_kit():
    raw = small(HERE / "SHA256SUMS")
    for name, pin in manifest(raw, digest(raw)).items():
        c.pinned(HERE / name, pin)
    evidence()
    return digest(raw)


def chains(mode, folder, source):
    importer, feed, coarse = (folder / k for k in ("triplelight-import-hdt", "hdt-pso", "coarse"))
    writer = ("writer", [coarse, str(c.N), "image.coarse", str(COARSE)])
    if mode == "file":
        first = [("dictionary", [importer, "--wdbench-codemap", source, "map"])]
        command = [sys.executable, "-IBS", "-Werror", HERE / "launch.py", feed, source, "map",
                   "--mib", "6144", "--prefix-bits", "9"]
    else:
        first = []
        command = [feed, "--codemap-pipe", importer, source, "map", "6894095612",
                   "1ab438b4dad0f5e61374244d0406600e02cf546354e4002412197c66afdd5c04",
                   "6144", "9", "full"]
    return first, [("producer", command), writer]


def run(mode, folder, pin, source, root):
    os.umask(0o077)
    root.mkdir(mode=0o700)
    work, record = root / "pending", root / "record"
    record.mkdir()
    step = "preflight"
    try:
        need(sys.platform == "darwin", "macOS only")
        resource.setrlimit(resource.RLIMIT_CORE, (0,0))
        limit = resource.getrlimit(resource.RLIMIT_FSIZE)[0]
        need(limit == resource.RLIM_INFINITY or limit >= COARSE, "file cap too low")
        kit = validate_kit()
        hdstat = stable(source)
        need(hdstat[2] == c.source["hdt_bytes"], "source length")
        raw = executables(folder, pin)
        write(record / "programs.txt", raw)
        work.mkdir()
        flush(work)
        free = shutil.disk_usage(work).free
        need(free >= MINIMUM, "need 12 GiB free")
        first, pair = chains(mode, folder, source)
        registration=arm(mode,pin)
        save(record / "plan.json", dict(registration=registration,version=VERSION, mode=mode, kit=kit, reference=BASE,
             rows=c.N, hdt_sha256=c.source["hdt_sha256"], binary_manifest=pin,
             programs=programs(raw,pin), platform=sys.platform, initial_free_B=free,
             minimum_free_B=MINIMUM, cpu_count=os.cpu_count(), python=sys.version.split()[0],
             machine=os.uname().machine, kernel=os.uname().release))
        print("registered", mode, digest(c.encode(registration)), flush=True)
        origin = clock()
        if first:
            step = "map"
            phase(mode, "map", first, work, record, origin)
            folder_map = work / "map"
            inventory(folder_map, ("dictionary.unified", "codes.json", "codes.u64le"))
            c.dictionary_log(small(record / "dictionary.stdout",0), small(record / "dictionary.stderr",128))
            receipt = small(folder_map / "codes.json",692)
            c.dictionary(receipt)
            need(c.size(folder_map / "dictionary.unified") == c.DICT and
                 c.size(folder_map / "codes.u64le") == c.CODES, "map sizes")
            write(record / "codes.json", receipt)
        step = "build"
        phase(mode, "build", pair, work, record, origin)
        elapsed = clock()-origin
        save(record / "construction.json", dict(wall_ns=elapsed))
        step = "admission"
        if not first:
            write(record / "codes.json", small(work / "map" / RECEIPT[mode], 692))
        result = analyze(record)
        need(artifacts(work, record, mode, False) == result["payload"], "payload")
        need(hdstat == stable(source) and raw == executables(folder, pin) and kit == validate_kit(),
             "unstable inputs")
        step = "link"
        db = work / "db"
        db.mkdir()
        os.link(work / "image.coarse", db / "graph.coarse")
        os.link(work / "map" / "dictionary.unified", db / "dictionary.unified")
        flush(db)
        flush(work)
        save(record / "summary.json", result)
        step = "seal"
        receipt = seal(record)
        need(verify_record(record, receipt) == result, "audit mismatch")
        step = "publish"
        need(not os.path.lexists(root / "ready"), "refuse replacement")
        work.rename(root / "ready")
        flush(root)
        print("ready", mode, elapsed, "ns", result["rows_per_s"], "rows/s", flush=True)
    except BaseException as exc:
        failure = dict(step=step, error=type(exc).__name__, published=(root/"ready").exists())
        save(record / "failure.json", failure)
        if (record / "SEAL").exists():
            (record / "SEAL").rename(record / "prior-seal")
        seal(record)
        raise


def interrupted(signum, frame):
    raise InterruptedError(signum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("file", "pipe"))
    parser.add_argument("bin", type=Path)
    parser.add_argument("pin")
    parser.add_argument("source", type=Path)
    parser.add_argument("fresh", type=Path)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    need(not os.path.lexists(args.fresh), "fresh destination")
    run(args.mode, args.bin.resolve(strict=True), args.pin, args.source.resolve(strict=True),
        args.fresh.parent.resolve(strict=True) / args.fresh.name)
