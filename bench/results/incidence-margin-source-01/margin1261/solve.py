"""Produce exact threshold policies for complete positive-degree histograms."""
import hashlib
import json
import re
import sys
from itertools import groupby
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan import Band, need, plan


def sha(b):
    return hashlib.sha256(b).hexdigest()


def parse(blob, frames):
    need(blob.startswith(b"frame\tside\tdegree\tcount\n") and blob.endswith(b"\n"), "framing")
    rows = blob.decode("ascii").split("\n")[1:-1]
    shape = re.compile(r"(0|[1-9][0-9]*)\t([RC])\t([1-9][0-9]*)\t([1-9][0-9]*)")
    for f in rows:
        m = shape.fullmatch(f)
        need(m, "noncanonical histogram field")
        fid, side, d, count = m.groups()
        need(int(fid) < frames and max(int(d), int(count)) < 2**32, "out of range")
        yield int(fid), side, int(d), int(count)


def histograms(blob, frames):
    count = 0
    for f, group in groupby(parse(blob, frames), lambda entry: entry[0]):
        need(f == count, "nonascending frame sequence")
        r, c = [], []
        for _, side, d, n in group:
            need(not c or side == "C", "misplaced row")
            axis = r if side == "R" else c
            need(not axis or axis[-1].degree > d, "nondecreasing degree")
            axis.append(Band(d, d, d, n))
        need(r and c, "two axes required")
        count += 1
        yield f, r, c
    need(count == frames, "missing frames")


def policies(blob, frames, edges):
    policy = ["frame\ts\tt\tkind\trow\tcol"]
    keys = "edges row_mode col_mode row_only col_only uniform local mixed forced variable corners"
    metrics = ["frame\t" + keys.replace(" ", "\t")]
    totals = dict.fromkeys(keys.split(), 0)
    for f, r, c in histograms(blob, frames):
        parts = plan(r, c)
        for p in parts:
            policy.append(f"{f}\t{p.start}\t{p.stop}\t{p.kind}\t{p.row}\t{p.col}")
        n = sum(b.degree * b.count for b in r)
        x = sum(p.row_only for p in parts)
        y = sum(p.col_only for p in parts)
        local = sum(min(p.row_only, p.col_only) for p in parts)
        mixed = sum(p.cost for p in parts)
        need(0 <= mixed <= local <= min(x, y) <= n, "dominance")
        forced = sum(p.stop-p.start for p in parts if p.kind == "forced")
        variable = sum(p.kind != "forced" for p in parts)
        corners = sum(p.kind in ("low", "high") for p in parts)
        vals = (n, n - max(v.degree*v.count for v in r),
                n - max(v.degree*v.count for v in c), x, y, min(x, y),
                local, mixed, forced, variable, corners)
        metrics.append("\t".join(map(str, (f, *vals))))
        for label, v in zip(totals, vals, strict=True):
            totals[label] += v
    need(totals["edges"] == edges, "total edge count")
    return (("\n".join(policy)+"\n").encode(), ("\n".join(metrics)+"\n").encode(), totals)


def main(source, commitment, target):
    out = Path(target)
    blob = Path(source).read_bytes()
    need(sha(blob) == commitment, "histogram digest")
    policy, table, totals = policies(blob, 8604, 1253567798)
    record = dict(histogram=commitment, policy=sha(policy), costs=sha(table), totals=totals)
    receipt = json.dumps(record, sort_keys=True, separators=(",", ":"))+"\n"
    out.mkdir(mode=0o700)
    for name, value in (("policy.tsv", policy), ("costs.tsv", table), ("summary.json", receipt.encode())):
        with (out / name).open("xb") as fp:
            fp.write(value)
    sys.stdout.write(receipt)


if __name__ == "__main__":
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "use -IBS")
    main(*sys.argv[1:])
