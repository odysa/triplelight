"""Registered sources, probes and arm order for the 100M follow-up."""

from dataclasses import asdict, dataclass
from pathlib import Path

import fanout
import matrix
import scale_scans
from resources import identity
from scale_policy import ADDRESS_BYTES, PASSES, SAMPLE, STARTS, TIMEOUT, read, require
from scale_public import HOT, repetition

REFERENCE = {
    "binding.json": "79dff63a124622a0ff15404bdfd2a59f23c68a89b2944fd87019d1150f201dbd",
    "matrix.json": "8ef7e8789bbb5d2545fd988b52fde53c938f182e8d2fb24077e2993945696b24",
    "feeds.json": "28a8223d7b70209b4860dfa5fdac0ad5bd50e4756a0d6be9a69ad6cd0b142bfd",
    "host.json": "1392c1ecb13182ae64db0509eaaae64158af51225ed932ac6e4a3f5774af75f7",
}

# The historical matrix.py resolver remains bound to scale-01.
# All D cells here reuse the very same physical image.
BULK = dict(
    matrix.options("D-fixed"),
    TL_SUCCINCT_SWEEP="large",
    TL_SUCCINCT_SWEEP_MIB="1792",
    TL_SUCCINCT_WIDE="pages",
    TL_SUCCINCT_FORK_SCAN="merge",
    TL_SUCCINCT_SOURCE="bounded",
    TL_SUCCINCT_PREFIX="window",
)
PAID = {"TL_SUCCINCT_REVERSE_PIPE": "paid"}
QUEUE = {"TL_SUCCINCT_MONOTONE": "131072"}


@dataclass(frozen=True)
class Recipe:
    command: str
    engine: str
    settings: dict
    reuse: str | None = None
    historical: bool = False


def succinct(flags, old=False):
    return Recipe("D", "succinct", flags, "D-fixed", old)


def recipes():
    return {
        "A": Recipe("A", "A-production", {}),
        "D-archive": succinct(matrix.options("D-fixed"), True),
        "D-fixed": succinct(matrix.options("D-fixed")),
        "D-bulk": succinct(BULK),
        "D-paid": succinct(BULK | PAID),
        "D-queue": succinct(BULK | QUEUE),
        "D-both": succinct(BULK | PAID | QUEUE),
        "E-current": Recipe("E-current", "adaptive", {}),
        "E-combined": Recipe("E-combined", "adaptive", {}),
        "F-axial": Recipe("F-axial", "axial", {}),
        "F-axial-single": Recipe("F-axial-single", "axial", {}),
        "F-axial-posting": Recipe("F-axial-posting", "axial", {}),
    }


DRIVERS = (
    "fanout",
    "matrix",
    "questions",
    "resources",
    "scale_policy",
    "scale_run",
    "scale_public",
    "scale_audit",
    "scale_scans",
    "rescue_plan",
    "rescue_run",
    "rescue_audit",
)


def design():
    arms = recipes()
    return dict(
        schema="scale-recovery-1",
        parent=REFERENCE,
        rows=SAMPLE,
        recipes={k: asdict(v) for k, v in arms.items()},
        launches=[list(row) for row in matrix.schedule(tuple(arms), STARTS)],
        input="cold",
        cache=list(PASSES),
        proof="unknown",
        phases={
            "build": TIMEOUT,
            "mixed": TIMEOUT,
            "scans": scale_scans.SECONDS,
            "fanout": TIMEOUT,
        },
        requests={"mixed": 697, "scans": 58, "fanout": 324},
        focus=list(HOT),
        draws=fanout.DRAWS,
        seed=fanout.SEED,
        quantiles=fanout.QUANTILES,
        address_space=ADDRESS_BYTES,
        min_free=7 << 30,
        driver={
            name: identity(Path(__file__).with_name(name + ".py")) for name in DRIVERS
        },
    )


class Archive:
    """Only public evidence is needed to bind and replay. Images stay on the VM."""

    def __init__(self, folder):
        self.folder = folder
        for name, sha in REFERENCE.items():
            require(identity(folder / name)["sha256"] == sha, "changed parent " + name)
        binding = read(folder / "binding.json")
        self.host = read(folder / "host.json")
        self.dump = binding["dump"]
        self.boot = binding["boot"]
        self.release = binding["release"]
        self.runs = read(folder / "matrix.json")["attempts"]
        require(
            self.dump == self.host["dump"] and self.dump["bytes"] == 24 * SAMPLE,
            "SPO identity",
        )
        require(
            self.release == self.host["binary"] and self.boot == self.host["boot"],
            "host drift",
        )
        require(identity(folder / "scans/plan.json") == binding["scans"], "scan pins")
        require(
            scale_scans.bind(folder) == read(folder / "scans/plan.json"), "scan answers"
        )
        queries, mixed, pins = matrix.packet(folder / "packet", self.dump)
        require(len(mixed) == 697 and pins == binding["packet"], "mixed pins")
        require(
            read(folder / "packet/manifest.json") == binding["oracle"],
            "oracle metadata",
        )
        self.distinct = repetition(folder)
        self.excluded = {(p, o) for _, p, o in binding["oracle"]["sample"]}
        self.hot = tuple(read(queries)[HOT[0]]["scan"][1:])
        require(self.hot in self.excluded, "missing repeated anchor")

    def build(self, start, arm):
        item = self.runs[f"{start:02}-{arm}"]["phases"][0]
        require(
            item["status"] == "ok" and item["action"] == "build",
            "missing historical build",
        )
        return item

    def image(self, arm):
        return self.folder / "runs" / ("00-" + arm) / "image"

    def check_inputs(self, legacy):
        require(identity(legacy) == self.release, "historical binary")
        require(identity(self.rows()) == self.dump, "SPO checksum")
        expected = self.build(0, "D-fixed")["image"]
        for arm in ("D-fixed", "D-span"):
            for start in range(STARTS):
                require(
                    self.build(start, arm)["image"] == expected,
                    "different succinct image",
                )
        require(identity(self.image("D-fixed")) == expected, "archived image checksum")

    def rows(self):
        return self.folder / "source/rows.bin"

    def packet(self, root, part, start):
        if part == "fanout":
            return matrix.packet(root / "fanout", self.dump)
        if part == "scans":
            return matrix.packet(self.folder / "scans" / str(start), None)
        require(part == "mixed", "unknown packet")
        return matrix.packet(self.folder / "packet", self.dump)
