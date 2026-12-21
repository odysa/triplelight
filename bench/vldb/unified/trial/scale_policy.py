"""Frozen trace policy for the systematic WDBench SPO projection."""

from hashlib import sha256
import json
from pathlib import Path

import matrix
from questions import Reference, encoded
from resources import identity

SOURCE_ROWS = 1_253_567_798
SAMPLE = 100_000_000
DRAWS = 17
SEED = 21764
LIMIT = 3_000_000
ARMS = (
    "A",
    "B",
    "C",
    "D-span",
    "D-fixed",
    "E",
    "E-anchors-fold",
    "F",
    "F-runs-reverse",
    "G-build-ranked",
    "G-joint-span-bounded",
)
STARTS = 2
TIMEOUT = 360
PASSES = ("cold", "warm")
ADDRESS_BYTES = 24 << 30
SOURCES = (
    "matrix.py",
    "questions.py",
    "resources.py",
    "scale_policy.py",
    "scale_audit.py",
    "group_panel.py",
    "scale_run.py",
    "scale_scans.py",
    "scale_feed.py",
    "scale_linux.sh",
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def design():
    """Identical across hosts. The concrete Linux binary is bound separately."""
    return dict(
        schema="unified-scale-v1",
        rows=SOURCE_ROWS,
        keep=SAMPLE,
        draws=DRAWS,
        seed=SEED,
        rows_retained_at_most=LIMIT,
        launches=[list(row) for row in matrix.schedule(ARMS, STARTS)],
        settings={k: matrix.options(k) for k in ARMS},
        builders=["subjects", "refine", "bands", "ranked"],
        input="cold",
        cache=list(PASSES),
        proof="unknown",
        phase_seconds=TIMEOUT,
        address_space=ADDRESS_BYTES,
        driver={name: identity(Path(__file__).with_name(name)) for name in SOURCES},
    )


def freeze(folder, binary, source, packet):
    """Bind the input, oracle and ordered phases before executing any arm."""
    from platform import machine, system
    import sys

    dump = identity(source / "rows.bin")
    require(dump["bytes"] == SAMPLE * 24, "unexpected projection size")
    require(system() == "Linux" and machine() == "x86_64", "measurement platform")
    _, gold, pins = matrix.packet(packet, dump)
    require(len(gold) == 41 * DRAWS, "unexpected denominator")
    return dict(
        design=design(),
        dump=dump,
        packet=pins,
        oracle=read(packet / "manifest.json"),
        release=identity(binary),
        boot=boot(),
        name=folder.name,
        python=list(sys.version_info[:3]),
    )


def boot():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def dispatch(lanes, n):
    """Which G label space does the guarded constructor actually use?"""
    require(len(lanes) == 16 and any(lanes), "missing label bounds")
    span = 0
    endpoints = []
    for lane, pair in enumerate(lanes):
        if pair is None:
            continue
        lo, hi = pair
        require(0 <= lo <= hi < 1 << 64 and lo >> 60 == hi >> 60 == lane, "label band")
        span += hi - lo + 1
        endpoints.extend([lo, hi])
    width = endpoints[-1] - endpoints[0] + 1
    return dict(
        width=width,
        span=span,
        refine="direct" if width <= n else "hash",
        bands="direct" if span <= n else "hash",
        ranked="rank" if span <= n * 16 else "hash",
    )


def oracle(source, folder):
    before = identity(source)
    require(before["bytes"] == SAMPLE * 24, "unexpected projection size")
    ref = Reference(source, DRAWS, SEED, LIMIT)
    ref.generate(folder)
    require(identity(source) == before, "changed row stream")
    files = {
        k: identity(folder / k)["sha256"] for k in ("queries.json", "expected.json")
    }
    matrix.save(
        folder / "manifest.json",
        dict(
            files=files,
            input_sha256=before["sha256"],
            witnesses=len(ref.rows),
            sampled_sha256=sha256(encoded(ref.sample)).hexdigest(),
            sample=ref.sample,
            requests=len(ref.questions),
            lanes=ref.lanes,
            labels=dispatch(ref.lanes, SAMPLE),
        ),
    )
    return len(ref.questions)
