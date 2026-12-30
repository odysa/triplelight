"""Count every direct-writer column using the independently captured coarse image ledger."""

import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAYOUT = "6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702"
PACK = "dd9e6fc51619d6d13502259d0d70d0575366897d8d50968dbe98717682543001"
IMAGE = "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
ACTUAL = 4_814_939_928
FIELDS = "i p n g axes mode b R hist_bits walk samples main tail bytes charged".split()


def need(ok, why):
    if not ok:
        raise ValueError(why)


def read(path, digest):
    need(path.is_file() and path.stat().st_size <= 2 << 20, "input cap")
    data = path.read_bytes()
    need(hashlib.sha256(data).hexdigest() == digest, "wrong compact ledger")
    return [
        {k: v if k == "mode" else int(v) for k, v in row.items()}
        for row in csv.DictReader(io.StringIO(data.decode("ascii")), delimiter="\t")
    ]


def charge(n, g, hist, sample, b, mode):
    cover = 8 * n + 32 * ((n + 63) // 64)
    rank = 8 * n + 4 * g + 32 * ((g + 63) // 64)
    cursors = 4 * n + 20 * g
    local = 8 * min(n, 1 << b) + 4 * (1 << 15) if mode == "I" else 0
    emission = 4 * n + 16 * g + hist + sample + local
    return (32 << 20) + max(cover, rank, cursors, emission)


def packed(bits):
    return 8 * ((bits + 63) // 64)


def h(d, t):
    if t == 0:
        return 0
    m, big = sorted((d, t))
    k = (big // m).bit_length() - 1
    return m * (k + 1) + (big >> k)


def project():
    plan = read(ROOT / "src/plan.tsv", LAYOUT)
    observed = read(ROOT / "prior/pack.tsv", PACK)
    ledger = bytearray()
    peak = largest = 0
    per_mode = Counter()
    nrows = 0
    total = 32 * (len(plan) + 1)
    for i, (p, r) in enumerate(zip(plan, observed, strict=True)):
        need(
            i == p["i"]
            and all(p[k] == r[k] for k in ("i", "p", "n", "mode", "b", "R")),
            "cohort",
        )
        n, g, hot, b, step, mode = (p[k] for k in ("n", "g", "hot", "b", "R", "mode"))
        q = 1 + ((n - 1) >> b)
        groups = (g - 1) // step
        upper = h(n, g * (q - 1))
        if g > 3:
            upper = min(upper, h(hot, 3 * (q - 1)) + h(n - hot, (g - 3) * (q - 1)))
        need(
            g * h(1, q - 1) <= r["hist_bits"] <= upper
            and packed(upper) == p["hist_max"] <= ((1 << 32) - 1) // 8,
            "EF bounds",
        )
        walk = 8 * groups
        samples = packed({"F": 0, "H": 32 * (q - 1), "I": (b + 1) * groups * q}[mode])
        main = packed(n * {"F": (g - 1).bit_length(), "H": 2, "I": b}[mode])
        tail = packed((n - hot) * (g - 4).bit_length()) if mode == "H" else 0
        size = 192 + p["axes"] + packed(r["hist_bits"]) + walk + samples + main + tail
        need(
            (walk, samples, main, tail, size)
            == tuple(r[k] for k in ("walk", "samples", "main", "tail", "actual")),
            "columns",
        )
        need(
            size <= p["frame_max"]
            and p["anchors"] == walk + samples
            and p["residual"] == main + tail,
            "geometry",
        )
        charged = charge(n, g, p["hist_max"], samples, b, mode)
        need(charged <= 2304 << 20, "writer allocation cap")
        row = dict(
            p,
            hist_bits=r["hist_bits"],
            walk=walk,
            samples=samples,
            main=main,
            tail=tail,
            bytes=size,
            charged=charged,
        )
        ledger.extend(("\t".join(str(row[k]) for k in FIELDS) + "\n").encode("ascii"))
        total += size
        nrows += n
        peak = max(peak, charged)
        if mode == "I":
            largest = max(largest, min(n, 1 << b))
        per_mode[mode] += n
    need(total == ACTUAL and nrows == 1253567798 and len(plan) == 8604, "cohort totals")
    return bytes(ledger), dict(
        expected=dict(rows=nrows, bytes=total, frames=len(plan), slots=0),
        layout_sha256=LAYOUT,
        pack_sha256=PACK,
        archive_sha256=IMAGE,
        ledger_bytes=len(ledger),
        ledger_sha256=hashlib.sha256(ledger).hexdigest(),
        max_logical_writer_budget=peak,
        max_local_slots=largest,
        edges=per_mode,
    )


if __name__ == "__main__":
    print(json.dumps(project()[1], indent=2, sort_keys=True))
