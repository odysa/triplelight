"""Run or replay the exact two-edge census on the same immutable fixture family."""

from pathlib import Path
from hashlib import file_digest
import argparse
import json
import os
import subprocess
import sys
import time


def need(allowed, reason):
    if not allowed:
        raise ValueError(reason)


def pin(path):
    with path.open("rb") as src:
        return file_digest(src, "sha256").hexdigest()


def write(path, data):
    with path.open("xb") as output:
        output.write(data)


def dump(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def load(raw):
    def unique(pairs):
        d = dict(pairs)
        need(len(d) == len(pairs), "duplicate key")
        return d

    def reject(value):
        raise ValueError(value)

    return json.loads(raw.decode(), object_pairs_hook=unique, parse_constant=reject, parse_float=reject)


def inventory(root):
    files = {}
    for path in sorted(root.rglob("*")):
        need(not path.is_symlink(), "link in capture")
        if path.is_dir():
            continue
        need(path.is_file(), "not regular")
        key = str(path.relative_to(root))
        if key != "inventory.json":
            files[key] = pin(path)
    return files


class Session:
    def __init__(self, root, bins, seal):
        self.root = root
        self.bins = bins
        self.commands = []
        self.refused = []
        self.stats = []
        if self.bins:
            self.root.mkdir(mode=0o700)
            self.check("binaries.json", dump({k: pin(p) for k, p in bins.items()}))
        else:
            need(pin(root / "inventory.json") == seal, "outer seal")
            self.check("inventory.json", dump(inventory(root)))

    def check(self, file, data):
        path = self.root / file
        if self.bins:
            write(path, data)
        need(path.read_bytes() == data, "mismatch in " + file)

    def execute(self, name, program, *args, refused=False):
        spec = [program, *args]
        folder = self.root / name
        if self.bins:
            folder.mkdir()
            begin = time.monotonic_ns()
            env = dict(
                LANG="C",
                LC_ALL="C",
                TZ="UTC",
                BENCH_CACHE_MIB="64",
                PIVOT_TRACE="1",
                RAYON_NUM_THREADS="1",
                RUST_TEST_THREADS="1",
            )
            with (folder / "out").open("xb") as out, (folder / "err").open("xb") as err:
                try:
                    status = subprocess.run(
                        [self.bins[program], *args],
                        env=env,
                        cwd=self.root,
                        stdout=out,
                        stderr=err,
                        stdin=subprocess.DEVNULL,
                        timeout=90,
                    ).returncode
                except subprocess.TimeoutExpired:
                    status = "timeout"
            write(
                folder / "end.json",
                dump(dict(code=status, wall_ns=time.monotonic_ns() - begin, argv=spec, refused=refused)),
            )
        result = load((folder / "end.json").read_bytes())
        rc = result["code"]
        body, trace = (folder / "out").read_bytes(), (folder / "err").read_bytes()
        need(result["argv"] == spec and result["refused"] is refused, name + " argv")
        need(type(rc) is int and type(result["wall_ns"]) is int and result["wall_ns"] > 0, name + " status")
        need(b"panicked" not in trace.lower(), name + " panic")
        self.commands.append(name)
        if refused:
            need(0 < rc < 126 and not body and trace, name + " invalid refusal")
            self.refused.append(name)
        else:
            need(rc == 0, name + " failed")
            if program == "pilot":
                self.stats.append(self.audit(name, args[0], trace, body))
        return body

    @staticmethod
    def audit(name, mode, trace, body):
        stats = [load(s) for s in trace.splitlines()]
        stages = ["open", "census", "gram", "publish", "complete"]
        counters = {}
        if mode == "gram-query":
            stages = ["open", "load", "answers", "complete"]
            counters = stats.pop(3)
            need(set(counters) == {"kind", "decoded_postings", "matched_rows", "requests"}, name + " schema")
            need(
                counters.pop("kind") == "gram_query" and counters["requests"] == len(body.splitlines()),
                name + " requests",
            )
            need(all(type(x) is int and x >= 0 for x in counters.values()), name + " counters")
        need([x["phase"] for x in stats] == stages, name + " stages")
        times = {}
        last = 0
        for x in stats:
            need(set(x) == {"phase", "elapsed_ns"}, name + " trace")
            current = x["elapsed_ns"]
            need(type(current) is int and current >= last, name + " clock")
            last = current
            times[x["phase"]] = last
        return dict(tag=name, timing=times, work=counters)

    def close(self, results):
        data = dict(results=results, commands=self.commands, rejections=self.refused, stats=self.stats)
        self.check("summary.json", dump(data))
        if self.bins:
            need(
                (self.root / "binaries.json").read_bytes() == dump({k: pin(p) for k, p in self.bins.items()}),
                "binary drift",
            )
        need(not list(self.root.rglob("*.part")), "dangling temporary")
        self.check("inventory.json", dump(inventory(self.root)))
        print(
            "commands",
            len(self.commands),
            "rejected",
            len(self.refused),
            "variants",
            len(results),
            "requests",
            sum(r["requests"] for r in results),
            "proof_sha=" + pin(self.root / "inventory.json"),
        )


def acquire(r, builders, reference):
    results = []
    images = {}
    for name, make in builders.items():
        graph = make()
        nt, pairs, base = name + ".nt", name + ".tsv", name + ".db"
        r.check(nt, graph.nt())
        r.check(pairs, graph.tsv())
        layout = "--orders=6" if name == "order6" else "--orders=4"
        r.execute(
            name + "-import", "db", "build-disk", nt, base, layout, "--build-external", "--parallel-load=1"
        )
        r.execute(name + "-verify", "db", "verify", base)
        images[base] = inventory(r.root / base)
        manifest = (r.root / base / "MANIFEST").read_bytes()
        if name == "tail":
            r.execute("decline-cap", "pilot", "gram-build", base, "large.bin", "0", "16", refused=True)
            need(not (r.root / "large.bin").exists(), "published oversized summary")
            continue
        first = None
        for threshold in (0, 1, 4, 64):
            key = name + "-" + str(threshold)
            dest = key + ".bin"
            build = load(r.execute(key + "-build", "pilot", "gram-build", base, dest, str(threshold), "16"))
            raw = r.execute(key + "-query", "pilot", "gram-query", base, dest, pairs)
            answers = [load(s) for s in raw.splitlines()]
            need(type(build["threshold"]) is int and threshold == build["threshold"]
                 and build["core_mib"] == 16, key + " configuration")
            record = reference.gate(graph, manifest, build, answers, (r.root / dest).read_bytes())
            need(first is None or first == answers, key + " threshold independence")
            if threshold == 0:
                need(not r.stats[-1]["work"]["decoded_postings"], "explicit pair read from deferred column")
            first = answers
            results.append(dict(key=key, **record))

    need(len(results) == 52 and sum(row["requests"] for row in results) == 8140, "panel size")
    base = "linked.db"
    leader = "linked-0.bin"
    filename = "linked.tsv"
    saved = (r.root / leader).read_bytes()

    def bad(key, *args):
        r.execute("reject-" + key, "pilot", *args, refused=True)
        need(
            not (r.root / "rejected.bin").exists() and (r.root / leader).read_bytes() == saved,
            key + " side effect",
        )

    bad("wrong-base", "gram-query", "swapped.db", leader, "swapped.tsv")
    bad("exists", "gram-build", base, leader, "1", "16")
    bad("threshold", "gram-build", base, "rejected.bin", "32769", "16")
    bad("zero", "gram-build", base, "rejected.bin", "0", "0")
    bad("excess", "gram-build", base, "rejected.bin", "0", "4097")
    bad("mode", "query", base, leader, filename)
    r.check("invalid.tsv", b"neither\turn:left\tin\turn:right\n")
    bad("direction", "gram-query", base, leader, "invalid.tsv")
    for tag, content in (
        ("short", saved[:-1]),
        ("extra", saved + b"x"),
        ("corrupt", saved[:-1] + bytes([saved[-1] ^ 1])),
    ):
        r.check(tag + ".bytes", content)
        bad(tag, "gram-query", base, tag + ".bytes", filename)
    for base, image in images.items():
        need(inventory(r.root / base) == image, "image drift")
    r.close(results)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("fixtures", type=Path)
    cli.add_argument("reference", type=Path)
    cli.add_argument("path", type=Path)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--acquire", metavar=("CLI", "PILOT"), type=Path, nargs=2)
    action.add_argument("--replay")
    args = cli.parse_args()
    sys.path[:0] = [str(p.resolve(strict=True)) for p in (args.fixtures, args.reference)]
    import fixtures
    import reference

    bins = (
        {k: p.resolve(strict=True) for k, p in zip(["db", "pilot"], args.acquire, strict=True)}
        if args.acquire
        else {}
    )
    session = Session(args.path.resolve(), bins, args.replay)
    acquire(session, fixtures.BUILDERS, reference)
