"""Disposable comparison against the pinned two-stage reference on generated data."""
import csv
import io
import json
from pathlib import Path
from struct import pack
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import need, workspace

I, B, L = (i << 60 for i in (1, 2, 3))
CAP = 100_000_000


def fixture():
    # A packet, a tie, a monotone loss, a nonidentity loss, crossing hot
    # subjects and cold tails, tagged gaps, page and rank-width boundaries.
    labels = [0, 2, 5, 9, 1, 2, 6, 9, 2, 3, 5, 8, 4, 5, 7, 9, 0, 2, 3, 5, 8, 9]
    groups = [
        [(I, L)],
        [(I + s, I) for s in range(65)],
        [(I + s, I) for s in range(257)],
        [(B + s, I + (s == 8190)) for s in range(8192)],
        [(B + min(k // 4, 4), I + v) for k, v in enumerate(labels)],
        [(I + s, I + v) for s in range(130) for v in range(5)],
        [(s, o) for s in [I, I + 1, B] for o in [I, B, L, L + (1 << 29) - 1]],
        [(I + s, I + (s * 127) % 129) for s in range(65_555)],
    ]
    # A subject can cross several complete mask words.
    groups.append([(I + s, I + o) for s in range(5) for o in range(259)])
    for n in (65_535, 65_536, 65_537, 65_540):
        groups.append([(I + x, I + (x * 39019) % n) for x in range(n)])
    triples = [(I + p, s, o) for p, group in enumerate(groups) for s, o in group]
    need(all(a < b for a, b in zip(triples, triples[1:])), "bad fixture order")
    return triples


def raw(triples):
    return b"".join(pack("<3Q", *row) for row in triples)


def invoke(args, data=b"", success=True):
    result = subprocess.run(args, input=data, capture_output=True, timeout=120)
    if success:
        result.check_returncode()
    else:
        need(result.returncode == 1, "expected rejection without crash")
    return result


def compare(held, rect, census, out):
    out.mkdir(mode=0o700)
    triples = fixture()
    data = raw(triples)
    count = str(len(triples))
    seg, old, new = (out / name for name in ("toy.seg", "oracle.held", "direct.held"))
    invoke([rect, "--limits", "300000000", "3221225472", "300000000",
            "segment", "build", count, seg, str(CAP)], data)
    source = invoke([census, "encode", seg, old, "300000000", "7168"])
    size = old.stat().st_size
    result = invoke([held, count, new, str(size)], data)
    need(new.read_bytes() == old.read_bytes(), "image bytes")
    ledger = csv.DictReader(io.StringIO(source.stdout.decode("ascii")), delimiter="\t")
    expected = []
    fields = "i n g axes fwd inv wire decision output".split()
    for row in ledger:
        decision, n, g = row["decision"], int(row["n"]), int(row["g"])
        slots = n if decision != "adopt" and int(row["inv"]) > 24 else 0
        expected.append([*(row[k] for k in fields), str(slots), str(workspace(n, g))])
    need({r[7] for r in expected} == {"adopt", "tie", "loss"}, "decision coverage")
    need(all(r[7] == "adopt" for r in expected[-4:]), "rank width coverage")
    summary = dict(rows=int(count), bytes=size, frames=len(expected),
                   adopted=sum(r[7] == "adopt" for r in expected),
                   slots=sum(int(r[9]) for r in expected))
    need(summary["slots"] >= 8192, "nontrivial inverse not exercised")
    need(result.stdout == "".join("\t".join(r)+"\n" for r in expected).encode(), "ledger")
    need(result.stderr == (json.dumps(summary, separators=(",", ":"))+"\n").encode(), "summary")
    for order in ("PSO", "POS"):
        oracle = data if order == "PSO" else raw(sorted((p, o, s) for p, s, o in triples))
        read = invoke([census, "emit", new, order, "7168"])
        need(read.stdout == oracle, order + " decoded bytes")
    refused = out / "reject.held"
    first = data[:24]
    for bad, n, cap in [
        (data, count, size - 1),
        (first + first, 2, CAP),
        (data[24:48] + first, 2, CAP),
        (first + b"x", 1, CAP),
        (first[:-1], 1, CAP),
        (raw([(B, I, I)]), 1, CAP),
        (raw([(I, L, I)]), 1, CAP),
        (raw([(I, I, I + (1 << 29))]), 1, CAP),
    ]:
        invoke([held, str(n), refused, str(cap)], bad, False)
        need(not refused.exists() and not list(out.glob(".rect*")), "partial image")
    invoke([held, "1", new, str(CAP)], first, False)
    need(new.read_bytes() == old.read_bytes(), "target overwritten")
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
