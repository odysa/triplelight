"""Check the redacted six-reader experiment. Does not run measured code."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import score115
import score116

ARMS = {
    "A115": ["verified", "cross", "direct", "interval", "direct-lift", "lift"],
    "A116": ["verified", "cross", "direct", "lift", "band", "band-lift"],
}
SCORERS = {"A115": score115, "A116": score116}
HEAD = "round id seat arm pair_first single_ns pair_ns block_ns answer".split()
LABELS = [f"{c}-{p}" for p in ("frozen", "extended") for c in ("bsbm", "lubm", "watdiv")]
FAMILIES = {
    "frozen": ("p0_heavy p0_rare p0_skew p0_absent_object p1_heavy p1_rare p1_skew "
               "p1_absent_object absent_predicate cross_heavy p0_cross_positive p1_cross_positive").split(),
    "extended": [axis+"_"+name for axis in "spo" for name in ("hit0", "hit1", "miss0", "miss1")],
}
ROUTES = {"free_p", "free_o", "same_p", "missing", "drive_identity", "drive_constant",
          "drive_cuts", "drive_matrix", "drive_tiny"}
TIMERS = ("single", "pair", "block")


def need(value, why):
    if not value:
        raise ValueError(why)


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def pinned(path, sha):
    raw = path.read_bytes()
    need(digest(raw) == sha, "pin mismatch "+path.name)
    return raw


def uint(x):
    return type(x) is int and x >= 0


def tsv(rows):
    return "".join("\t".join(map(str, r))+"\n" for r in rows).encode()


def requests(labels, kinds, packet):
    """Restore only equalities needed by the historical score functions."""
    need(len(labels) == 24 and len(kinds) in (0, 24), "packet size")
    result = []
    for i, row in enumerate(labels):
        need(len(row) == 6 and all(uint(x) for x in row), "request fields")
        axis, left, right, answer, functional, different = row
        need(axis == (i//8 if packet == "extended" else 0) and max(left, right) <= 1_000_000
             and answer <= min(left, right) and max(functional, different) <= 1, "request range")
        if i % 2:
            need(labels[i-1] == [axis, right, left, answer, functional, different], "mirrored degree")
        name = FAMILIES[packet][i//2] + ("_f", "_r")[i%2]
        if packet == "extended":
            need(min(left, right) > 0 and ("_hit" in name) == (answer > 0), "extension polarity")
        if kinds:
            expected = ("free_p" if axis == 1 else "free_o" if axis == 2 else
                        "same_p" if not different else "missing" if not min(left, right) else None)
            need(kinds[i] in ROUTES and (kinds[i] == expected if expected else kinds[i].startswith("drive_")),
                 "route mismatch")
        # Distinct placeholders in the second bound field. Neither placeholder
        # is a source key. The first-field equality drives one group.
        a, b = [0, 0], [different, 1]
        if i % 2:
            a, b = b, a
        result.append([i, name, axis, *a, left, *b, right, answer, functional])
    return result


def measure(panel, arms, offset):
    """Independently reconstruct the exact captured clock file and its schedule."""
    clocks = panel["turns"]
    need(len(clocks) == 1728, "turn count")
    zeros = [0, 0, 0]
    for i, row in enumerate(clocks):
        need(len(row) == 9, "turn shape")
        r, j = divmod(i, 144)
        pos, seat = divmod(j, 6)
        q = (pos+5*r) % 24
        a = (r+q+offset+(0, 1, 5, 2, 4, 3)[seat]) % 6
        need(all(uint(x) for x in row[:3]+row[4:]) and
             row[:5] == [r, q, seat, arms[a], (r//6+q+offset) % 2], "schedule")
        need(row[8] == panel["requests"][q][3], "answer mismatch")
        for k in range(3):
            zeros[k] += row[5+k] == 0
    raw = tsv([HEAD]+clocks)
    need(digest(raw) == panel["stdout"], "raw clock commitment")
    return raw, zeros


def verify_panels(release, panels, dest):
    version = release["version"]
    arms = ARMS[version]
    need(release["arms"] == arms and release["primary"] == arms[5]+"/cross", "treatment")
    need(len(panels) == 6, "process count")
    runs, censuses = [], []
    for i, (p, label) in enumerate(zip(panels, LABELS, strict=True)):
        need(set(p) == {"label", "requests", "routes", "turns", "stdout", "bytes", "diagnostics"}
             and p["label"] == label, "process identity")
        packet = label.split("-")[1]
        need(len(p["routes"]) == (24 if version == "A116" else 0), "route roster")
        data = requests(p["requests"], p["routes"], packet)
        sizes = p["bytes"]
        need(len(sizes) == 6 and all(len(x) == 2 and all(map(uint, x)) and x[1] >= x[0] > 0 for x in sizes),
             "byte accounting")
        if i >= 3:
            need(sizes == panels[i-3]["bytes"], "packet image drift")
        ties = ((0, 1), (2, 4), (3, 5)) if version == "A115" else ((0, 1), (4, 5))
        need(all(sizes[a][0] == sizes[b][0] for a, b in ties), "image pairing")
        diag = tsv([["verified", arm, *x, 24] for arm, x in zip(arms, sizes, strict=True)])
        need(digest(diag) == p["diagnostics"], "attestation")
        out, zeros = measure(p, arms, i)
        (dest/"prepare"/(label+".tsv")).write_bytes(tsv(data))
        (dest/"prepare"/(label+".routes.json")).write_bytes(canonical(p["routes"]))
        (dest/"time"/(label+".out")).write_bytes(out)
        runs.append({"label": label, "offset": i})
        censuses.append(zeros)
    return runs, censuses


def rows(data):
    return list(csv.DictReader(io.StringIO(data.decode()), delimiter="\t", strict=True))


def same_table(expected, actual):
    """Permit only precision-level libm differences in calculated floating fields."""
    if expected == actual:
        return
    a, b = rows(expected), rows(actual)
    need(len(a) == len(b) and list(a[0]) == list(b[0]), "table shape")
    for old, new in zip(a, b, strict=True):
        for k, v in old.items():
            if new[k] == v:
                continue
            need(k.endswith("_ratio") or k.startswith(("ratio_", "omit_")) or
                 k in ("worst", "serial_qps", "dropped_reference_share"), "discrete table drift")
            need(v and new[k] and math.isclose(float(v), float(new[k]), rel_tol=1e-13), "ratio drift")


def replay(directory, pin):
    raw = pinned(directory/"index.json", pin)
    release = json.loads(raw)
    need(canonical(release) == raw and set(release) ==
         {"version", "arms", "primary", "worker", "phases", "scorer", "files"}, "release fields")
    scorer = SCORERS[release["version"]]
    pinned(Path(scorer.__file__), release["scorer"])
    need(len(release["phases"]) == 4 and all(re.fullmatch("[a-f0-9]{64}", h)
         for h in release["phases"] + [release["worker"]]), "source pins")
    files = release["files"]
    need({f.name for f in directory.iterdir()} == set(files) | {"index.json"}, "file roster")
    blobs = {k: gzip.decompress(pinned(directory/k, v)) for k, v in files.items()}
    buf = blobs.pop("panel.json.gz")
    panels = json.loads(buf)
    need(canonical(panels) == buf, "canonical panels")
    with TemporaryDirectory() as t:
        dest = Path(t)
        for phase in ("prepare", "time", "score"):
            (dest/phase).mkdir()
        runs, zeros = verify_panels(release, panels, dest)
        scorer.reduce(dest, runs, release["arms"])
        outputs = {p.name+".gz": p.read_bytes() for p in (dest/"score").iterdir()}
        need(outputs.keys() == blobs.keys(), "table roster")
        for k, generated in outputs.items():
            same_table(blobs[k], generated)
    timers = rows(blobs["timers.tsv.gz"])
    counts = [sum(int(r["zeros"]) for r in timers if int(r["n"]) == n) for n in (1, 2, 16)]
    need(counts == list(map(sum, zip(*zeros))) and counts[2] == 0 and
         sum(int(r["calls"]) for r in timers) == 196992, "timer census")
    primary = [r for r in rows(blobs["groups.tsv.gz"]) if r["primary"] == "True" and r["group"] == "all"]
    need([r["panel"] for r in primary] == LABELS, "primary roster")
    return counts, primary


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("directory", type=Path)
    cli.add_argument("--sha256", required=True)
    args = cli.parse_args()
    zeros, summary = replay(args.directory, args.sha256)
    print("196992 calls, zero intervals (1, 2, 16)", *zeros)
    print("panel candidate reference block_gmean summed_ratio wins losses ties")
    for r in summary:
        print(*(r[k] for k in ("panel", "arm", "reference", "block_ratio", "total_ratio", "wins", "losses", "ties")))
