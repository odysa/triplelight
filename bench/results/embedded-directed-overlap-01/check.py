from pathlib import Path
import csv
import struct
import re
from hashlib import sha256
from statistics import median, mean
from collections import Counter

if not __debug__:
    raise RuntimeError("run with assertions")

base = Path("../embedded-bridge-volume-01")
for line in Path("SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ")
    assert sha256(Path(name).read_bytes()).hexdigest() == digest, name
build = Path("build")
raw = (build / "0-matrix.bin").read_bytes()
packed = (build / "directed.bin").read_bytes()
pin = "9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557"
assert len(raw) == 263168 and packed[:72] == b"TLPAIR01" + pin.encode()
assert len(set(struct.unpack_from("<256I", raw))) == 256
assert Path("binary.txt").read_bytes() == Path("transfer/binary.txt").read_bytes()
rank = {}
offset = 72
for j, line in enumerate((build / "0-matrix.tsv").read_text().splitlines()):
    index, name, freq = line.split("\t")
    assert j == int(index) and int(freq) > 0
    rank[name] = j
    encoded = f"<{name}>".encode()
    assert (
        packed[offset : offset + 2 + len(encoded)]
        == struct.pack("<H", len(encoded)) + encoded
    )
    offset += 2 + len(encoded)
assert len(rank) == 256 and packed[offset:] == raw[1024:]


def cell(a, b):
    return struct.unpack_from("<I", raw, 1024 + 4 * (256 * a + b))[0]


for j in range(256):
    assert max(cell(i, j) for i in range(256)) == cell(j, j)
for line in (build / "artifacts.txt").read_text().splitlines():
    digest, name = line.split("  ")
    assert (
        digest
        == sha256(
            (build / re.sub(r"^[12]-matrix", "0-matrix", name)).read_bytes()
        ).hexdigest()
    )
for mode in ("scan", "matrix"):
    logs = [(build / f"{i}-{mode}.log").read_text() for i in range(3)]
    for phase in ("rank", "sweep"):
        values = [float(re.search(phase + r"_s=([0-9.]+)", s)[1]) for s in logs]
        print(mode, phase, values, median(values))


def table(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


orders = {}
bags = {}


def remember(r, choice):
    k = r["key"]
    assert int(r["rows"]) == int(refs[k]["rows"])
    assert orders.setdefault((k, choice), r["sha256"]) == r["sha256"], (k, choice)
    assert bags.setdefault(k, r["bag"]) == r["bag"]


refs = {
    r["key"]: r for f in ("counts.tsv", "parity/counts.tsv") for r in table(base / f)
}
keys = list(refs)
assert len(keys) == 25
for f in ("relaxed.tsv", "parity/relaxed.tsv"):
    for r in table(base / f):
        if r["state"] == "ok" and r["arm"] in ("normal", "repeat"):
            remember(r, r["arm"])
remember(table(base / "verify.tsv")[0], "normal")
assert len(orders) == 50 and len(bags) == 25
overlap = {
    (r["a"], r["b"]): int(r["reverse_probes"]) for r in table(base / "overlap.tsv")
}
arms = ["normal", "parity", "directed"]

extra = table("transfer/counts.tsv")
refs.update({r["key"]: r for r in extra})
for r in table("transfer/overlap.tsv"):
    pair = (r["a"], r["b"])
    assert overlap.setdefault(pair, int(r["reverse_probes"])) == int(
        r["reverse_probes"]
    )
assert len(overlap) == 12
for pair, value in sorted(overlap.items()):
    a, b = (rank["http://www.wikidata.org/prop/direct/P" + s] for s in pair)
    assert cell(a, b) == value
    print(pair, a, b, value)
for prefix in (16, 32, 64, 128, 256):
    covered = sum(
        all(rank["http://www.wikidata.org/prop/direct/P" + s] < prefix for s in pair)
        for pair in overlap
    )
    print("prefix", prefix, covered, "of", len(overlap))


def audit(folder, keys, groups, labels):
    data = {}
    for label, t in labels:
        rows = table(folder / f"{label}.tsv")
        assert len(rows) == len(keys) * 3
        for j, r in enumerate(rows):
            i, p = divmod(j, 3)
            k = keys[i]
            a = arms[(i + p + t) % 3]
            assert (r["key"], r["arm"], int(r["pos"]), int(r["index"])) == (k, a, p, i)
            assert r["path"] == "star" and r["state"] in ("ok", "timeout")
            assert int(r["peak"]) <= 16 << 20 and int(r["spill"]) == 0
            assert 0 <= int(r["rows"]) <= int(refs[k]["rows"])
            assert 0 <= int(r["first_ns"]) <= int(r["ns"])
            assert (
                len(bytes.fromhex(r["sha256"])) == 32
                and len(bytes.fromhex(r["bag"])) == 16
            )
            assert 2 <= int(refs[k]["guard_keys"]) <= 512
            if label == "relaxed":
                assert r["state"] == "ok"
            if r["state"] == "ok":
                pair = (
                    ("1082", "17")
                    if k.startswith("multiple")
                    else tuple(k.split("/")[1].split("-")[:2])
                )
                limit = (
                    overlap[pair]
                    if a == "directed"
                    else min(int(refs[k]["left_edges"]), int(refs[k]["bridge_edges"]))
                )
                flip = a != "normal" and int(refs[k]["probes"]) > limit
                remember(r, "repeat" if flip else "normal")
            data[label, k, a] = r
        for a in arms:
            log = (folder / f"{label}-{a}.err").read_text().splitlines()
            assert "pair-stats heap=266240" in log
            assert f"sha256={pin}" in log[0] and "edges=1253567798" in log[0]
            [rss] = [int(s.split()[0]) for s in log if "maximum resident set size" in s]
            print("rss", folder, label, a, rss)
            assert [s.split()[1] for s in log if s.startswith("request ")] == keys
    for subset in groups:
        for a in arms:
            obs = [data[f"run{t}", k, a] for t in range(3) for k in subset]
            ok = sum(r["state"] == "ok" for r in obs)
            print(
                subset[0],
                a,
                len(obs),
                ok,
                round(ok * 1e9 / sum(int(r["ns"]) for r in obs), 5),
                round(mean(int(r["peak"]) for r in obs), 2),
                max(int(r["peak"]) for r in obs),
                *[
                    round(
                        sorted(int(r["ns"]) for r in obs)[
                            (q * len(obs) + 99) // 100 - 1
                        ]
                        / 1e6,
                        3,
                    )
                    for q in (50, 95, 99)
                ],
            )
        for a in arms[:2]:
            print(
                a,
                sorted(
                    Counter(
                        (
                            data[f"run{t}", k, a]["state"],
                            data[f"run{t}", k, "directed"]["state"],
                        )
                        for t in range(3)
                        for k in subset
                    ).items()
                ),
            )
    if len(keys) == 8:
        print(
            "relaxed complete",
            sum(data["relaxed", k, a]["state"] == "ok" for k in keys for a in arms),
        )
    for k in keys:
        print(
            k,
            *[
                sum(data[f"run{t}", k, a]["state"] == "ok" for t in range(3))
                for a in arms
            ],
        )


runs = [(f"run{t}", t) for t in range(3)]
audit(Path("."), keys, [keys[:16], keys[16:17], keys[17:]], runs)
transfer = [r["key"] for r in extra]
assert len(transfer) == len(set(transfer)) == 8
audit(Path("transfer"), transfer, [transfer], [("relaxed", 0)] + runs)
assert len(bags) == 33
