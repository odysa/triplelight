"""Secondary constructions over the exact scale trial projection. No query timing claims."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
from struct import Struct

from matrix import save
from resources import cache, identity, run
from scale_policy import SAMPLE, SEED, boot, read, require

TRIPLE = Struct("<3Q")
PROBE = Struct("<4Q")
GRIDS = ("auto", "monge", "online", "rolling")
ARMS = ("pages", *GRIDS)
POINT_CAP = 3600
CAP = 1800
RESERVE = 10 << 30
KINDS = ("hit", "miss", "pair", "unit", "seek")


def sample(source, count):
    """Take the first four registered ranks. Validate a deterministic absent object."""
    from random import Random

    with source.open("rb") as stream:

        def row(i):
            stream.seek(i * TRIPLE.size)
            return TRIPLE.unpack(stream.read(TRIPLE.size))

        for i in Random(SEED).choices(range(count), k=4):
            s, p, o = row(i)
            missing = o ^ (1 << 62)
            lo, hi = 0, count
            while lo < hi:
                mid = (lo + hi) // 2
                if row(mid) < (s, p, missing):
                    lo = mid + 1
                else:
                    hi = mid
            require(
                lo == count or row(lo) != (s, p, missing), "negative anchor present"
            )
            yield [s, p, o, missing]


def parse_text(folder):
    parts = [k.split("=", 1) for k in (folder / "stdout").read_text().split()]
    fields = {key: int(value) for key, value in parts}
    require(len(fields) == len(parts), "duplicate text counter")
    return fields


def parse_answers(file, with_samples):
    out = {}
    for line in file.read_text().splitlines():
        row = json.loads(line)
        key = (
            (row["order"], row["sample"], row["kind"])
            if "kind" in row
            else row["order"]
        )
        require(key not in out, "duplicate probe")
        require(type(row["hash"]) is int and type(row["rows"]) is int, "numeric output")
        out[key] = row["rows"], row["hash"]
    expected = {(o, i, k) for o in range(6) for i in range(4) for k in KINDS}
    if with_samples:
        expected.update(range(6))
    require(set(out) == expected, "incomplete reference")
    for key, (n, _) in out.items():
        if isinstance(key, tuple) and key[2] in ("hit", "miss"):
            require(n == int(key[2] == "hit"), "wrong probe")
    return out


def verify_disk(row, order, gold, build):
    require(row["order"] == order and row["batch"] == 256, "order or batch")
    require((row["rows"], row["hash"]) == gold, "wrong ordered answer")
    require(
        row["file_read_bytes"] == row["file_bytes"] == build["image_bytes"],
        "scan bytes",
    )
    require(
        row["window_reads"] == (build["rows"] + 255) // 256 and row["reopened"] == 0,
        "windows",
    )


@dataclass
class Run:
    source: Path
    count: int
    tools: Path
    output: Path

    def phase(self, label, command, deadline=CAP, cold=None):
        folder = self.output / label
        folder.mkdir(parents=True)
        state = cache([cold], "cold") if cold else {"state": "unknown"}
        save(folder / "cache.json", state)
        require(state.get("verified", True), "unverified input")
        meta = run(folder, command, {}, deadline, sample=True)
        save(folder / "resources.json", meta)
        return folder, meta["status"]

    def truth(self):
        anchors = list(sample(self.source, self.count))
        trace = self.output / "trace"
        trace.write_bytes(b"".join(PROBE.pack(*row) for row in anchors))
        folder, status = self.phase(
            "truth", [self.tools / "tile", self.source, "truth", str(self.count), trace]
        )
        require(status == "ok", "raw truth " + status)
        gold = parse_answers(folder / "stdout", True)
        require(all(gold[k][0] == self.count for k in range(6)), "truth length")
        return gold

    def adaptive(self, name, gold):
        tile = self.tools / "tile"
        tree = self.output / name
        spill = tree / "build/scratch/spill"
        image = tree / "image"
        folder, status = self.phase(
            name + "/build",
            [tile, self.source, "stream", name + "256", spill, image],
            cold=self.source,
        )
        require(status == "ok", "build " + status)
        build = read(folder / "stdout")
        require(
            build["mode"] == name and build["rows"] == build["checked"] == self.count,
            "construction count",
        )
        require(
            build["input_bytes"] == TRIPLE.size * self.count
            and build["scratch_bytes"] == spill.stat().st_size == 0,
            "spill accounting",
        )
        sig = identity(image)
        save(tree / "image.json", sig)
        require(
            sig["bytes"]
            == build["image_bytes"]
            == sum(build[k] for k in ("payload", "navigation", "replicas", "framing")),
            "size",
        )
        for k in range(6):
            folder, status = self.phase(
                name + "/disk-" + str(k),
                [tile, image, "disk", str(k), "256"],
                cold=image,
            )
            require(status == "ok", f"disk {k} {status}")
            verify_disk(read(folder / "stdout"), k, gold[k], build)
        folder, status = self.phase(
            name + "/peek",
            [tile, image, "peek", "256", self.output / "trace"],
            cold=image,
        )
        require(status == "ok", "peek " + status)
        observed = parse_answers(folder / "stdout", False)
        require(all(gold[k] == v for k, v in observed.items()), "probe answer")
        require(identity(image) == sig, "image drift")

    def grammar(self):
        binary = self.tools / "scan"
        tree = self.output / "pages"
        spill = tree / "build/scratch/runs"
        image = tree / "image"
        args = ["file", self.source, "65536"]
        folder, status = self.phase(
            "pages/build", [binary, "pages", *args, spill, image], cold=self.source
        )
        require(status == "ok", "build " + status)
        build = parse_text(folder)
        sig = identity(image)
        save(tree / "image.json", sig)
        require(
            build["rows"] == build["source"] == self.count
            and build["spill"] == spill.stat().st_size,
            "grammar count or spill",
        )
        require(
            sig["bytes"]
            == build["bytes"]
            == sum(build[k] for k in ("payload", "navigation", "replicas", "framing")),
            "size",
        )
        verify = [*args, "unused", image]
        folder, status = self.phase(
            "pages/smaller", [binary, "smaller-spo", *verify], cold=image
        )
        if status != "ok":
            require(
                "SPO sweep declined" in (folder / "stderr").read_text(),
                "sweep " + status,
            )
            folder, status = self.phase(
                "pages/point",
                [binary, "verify-spo", *verify],
                deadline=POINT_CAP,
                cold=image,
            )
        require(status == "ok", "verify " + status)
        fields = parse_text(folder)
        require(
            fields["verified"] == 1 and fields["distinct"] == self.count, "wrong SPO"
        )
        require(identity(image) == sig, "image drift")
        return folder.name

    def measure(self, machine, source_pin):
        self.output.mkdir()
        require(
            identity(self.source) == source_pin
            and source_pin["bytes"] == self.count * 24,
            "wrong starting dump",
        )
        require(machine == boot(), "restarted")
        tools = {name: identity(self.tools / name) for name in ("scan", "tile")}
        save(
            self.output / "design.json",
            dict(
                arms=ARMS,
                rows=self.count,
                tools=tools,
                boot=machine,
                source=source_pin,
                timeout=CAP,
                point_timeout=POINT_CAP,
            ),
        )
        statuses = {}
        gold = None
        for name in ("truth", *ARMS):
            require(machine == boot(), "restarted")
            print("starting", name, flush=True)
            try:
                require(
                    shutil.disk_usage(self.output).free >= RESERVE, "disk reservation"
                )
                if name == "pages":
                    path = self.grammar()
                    statuses[name] = "ok-" + path
                elif name == "truth":
                    gold = self.truth()
                    statuses[name] = "ok"
                else:
                    require(gold is not None, "no reference")
                    self.adaptive(name, gold)
                    statuses[name] = "ok"
            except (ValueError, KeyError, TypeError, OSError) as exc:
                statuses[name] = "failed " + type(exc).__name__ + " " + str(exc)
            print(name, statuses[name], flush=True)
            save(self.output / (name + ".json"), dict(status=statuses[name]))
        save(self.output / "status.json", statuses)
        require(
            boot() == machine and identity(self.source) == source_pin,
            "source or boot changed",
        )
        require(
            all(identity(self.tools / name) == sig for name, sig in tools.items()),
            "tool drift",
        )
        print(dict(Counter(statuses.values())))
        return int(any(not x.startswith("ok") for x in statuses.values()))


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("tools", "trial", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    host = read(args.trial / "host.json")
    job = Run(args.trial / "source/rows.bin", SAMPLE, args.tools, args.output)
    return job.measure(host["boot"], host["dump"])


if __name__ == "__main__":
    raise SystemExit(main())
