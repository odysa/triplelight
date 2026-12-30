"""One frozen structural sample. No query outcomes, images or timings enter selection."""

import csv
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
COARSE = HERE.parent / "coarse1079"
ACCESS = "8531b36aa7a9664a03b0ccb9d6054e3e1d67a15ad19b857071383870e32c7ac8"
PLAN = "6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702"
COLUMNS = "0979687ec2c608b5e2e47a77e2d7cfcafbf3f137bd3c4f74c267cb0612245f8f"
MINI_PLAN = "3496b7d37d38344f1be8585ac1270621650d2dfd94c3f765da5d688a7f0c78b1"
PANEL = "7ad0b4f86c18e000802b3a0dde2a53be0c3b864ca6165011e9140cb4aed7ad16"
LEVELS = (512, 16384, 262144, 4194304)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path, pin, limit=2 << 20):
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
        "invalid input size",
    )
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == pin, "digest mismatch in " + path.name)
    return raw


def readers():
    folder = COARSE / "access"
    for item in read(folder / "SHA256SUMS", ACCESS).decode().splitlines():
        pin, name = item.split("  ")
        read(folder / name, pin)
    read(HERE / "columns.py", COLUMNS)
    sys.path.insert(0, str(folder))
    import access
    import wire

    require(
        Path(access.__file__) == folder / "access.py"
        and Path(wire.__file__) == folder / "wire.py",
        "wrong access code",
    )
    return access, wire


def plans(path, pin):
    rows = csv.DictReader(read(path, pin).decode().splitlines(), delimiter="\t")
    return [{k: v if k == "mode" else int(v) for k, v in row.items()} for row in rows]


def tier(row):
    return sum(row["n"] > t for t in LEVELS)


def group_bound(row):
    c = min(row["R"], row["g"])
    return min(row["n"] - row["g"] + c, c * ((row["n"] - 1) >> row["b"]))


def token(row, suffix=""):
    return sha256(f"coarse-matrix-v1/{row['p']}{suffix}".encode()).hexdigest()


def sample():
    rows = plans(COARSE / "plan.tsv", PLAN)
    chosen = {}
    for mode in "FHI":
        candidates = [r for r in rows if r["mode"] == mode]
        for k in range(5):
            cell = sorted([r for r in candidates if tier(r) == k], key=token)
            for r in cell[:4]:
                chosen[r["i"]] = "sample"
        for label, key in [("largest", lambda a: a["n"]), ("group", group_bound)]:
            chosen.setdefault(max(candidates, key=key)["i"], label)
    for i in (66, 1690):
        chosen.setdefault(i, "pair")
    return [rows[i] | dict(cohort=chosen[i]) for i in sorted(chosen)]


def encode(rows):
    fields = "i p n g mode b R".split()
    lines = ["\t".join(fields) + "\ttier\tcohort\tseed\n"]
    for r in rows:
        values = [r[k] for k in fields] + [tier(r), r["cohort"], token(r)]
        lines.append("\t".join(map(str, values)) + "\n")
    return "".join(lines).encode()


def registered():
    rows = sample()
    require(encode(rows) == read(HERE / "panel.tsv", PANEL), "sample changed")
    require(
        len(rows) == 62 and sum(r["n"] for r in rows) == 704455475, "sample dimensions"
    )
    return rows


def points(row):
    n = row["n"]
    block = 1 << row["b"]
    pick = int(token(row, "/pso"), 16) % n
    pos = int(token(row, "/pos"), 16) % n
    sites = {0, n - 1, pick}
    boundary = (n - 1) // block * block
    if boundary:
        sites.update((boundary - 1, boundary))
    return pick, sorted(sites), sorted({0, pos, n - 1})


def population(tiny):
    if tiny:
        return [r | dict(cohort="fixture") for r in plans(HERE / "mini.tsv", MINI_PLAN)]
    return registered()


def partners(rows, tiny):
    a, b = (1, 6) if tiny else (66, 1690)
    ids = {r["i"]: r["p"] for r in rows}
    return {a: ids[b], b: ids[a]}


if __name__ == "__main__":
    sys.stdout.buffer.write(encode(sample()))
