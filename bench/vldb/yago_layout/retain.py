"""Build the integrated YAGO images and retain the term files only after a verified export."""

import argparse
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yago_http"))
from local_engines import executable
from local_meter import build, clean_env, files, Guard
from protocol import FROZEN, RELEASES, digest, policy, registered, require
from storage import store_files

DUMPS = {
    "compact": "16715ad538bc4eb29eeffb3373fc9146d1801c5f441c1ddf280464f176a89380",
    "expanded": "4282041365cd7aa9dab378f66ec1f6e9712346ae47cb741abfdacb648ec091ac",
}


def save(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")


def ingest(binary, nt, work, logs, flags, stats, *, meter=Guard):
    db = work / "db"
    (work / "tmp").mkdir()
    with meter(work) as guard:
        stats["scratch"] = guard.metrics
        stats["load"] = {}
        command = [binary, "build-disk", nt, db, "--build-external", "--parallel-load=1", "--build-memory-mb=256"]
        build(command, work, clean_env(work, flags), logs / "build.log", stats["load"], guard)
        guard.check()
    stats["snapshot"] = store_files(db, 4)
    stats["store"] = files(db)
    return db


def retain(args, scale, binary):
    logs = args.output / scale
    logs.mkdir()
    graph = args.panel / f"{scale}.nt"
    info = registered(scale)[0]
    flags = policy()["build"]
    stats = dict(scale=scale, options=flags, candidate=digest(binary), reader=digest(args.dump), nt=digest(graph))
    try:
        require(stats["nt"] == info["nt"], "different graph")
        with TemporaryDirectory(dir=logs) as directory:
            work = Path(directory)
            db = ingest(binary, graph, work, logs, flags, stats)
            raw = work / "rows.bin"
            output = logs / "native.json"
            stats["export"] = {}
            with Guard(work, continuing=True) as guard, output.open("xb") as stream:
                build([args.dump, "C", db, raw], work, clean_env(work, {}), logs / "dump.log",
                      stats["export"], guard, output=stream)
                guard.check()
            proof = json.loads(output.read_bytes())
            require(proof["dictionary_sha256"] == digest(db / "dictionary.unified")
                    and proof["dictionary_bytes"] == (db / "dictionary.unified").stat().st_size
                    and proof["manifest_bytes"] == (db / "MANIFEST").stat().st_size
                    and proof["native_bytes"] == stats["store"]["logical"]
                    and proof["encoding"] == "u64le[3]" and proof["order"] == "SPO"
                    and proof["rows"] == info["triples"] and proof["layout"] == "C"
                    and proof["dump_bytes"] == raw.stat().st_size == 24 * info["triples"]
                    and proof["dump_sha256"] == digest(raw) == DUMPS[scale], "export mismatch")
            target = logs / "terms"
            target.mkdir(mode=0o700)
            for name in ("MANIFEST", "dictionary.unified"):
                dst = target / name
                shutil.copyfile(db / name, dst)
                dst.chmod(0o600)
                require(digest(dst) == digest(db / name), "changed term files")
            stats["verified"] = DUMPS[scale]
            print(scale, proof, flush=True)
    finally:
        save(logs / "receipt.json", stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("panel", "release", "dump", "output"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    binary = executable(args.release, RELEASES["candidate"])
    args.output.mkdir()
    for scale in FROZEN:
        retain(args, scale, binary)


if __name__ == "__main__":
    main()
