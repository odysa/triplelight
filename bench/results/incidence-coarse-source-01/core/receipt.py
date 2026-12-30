"""Offline receipt gate for a registered full acquisition. Never opens the graph."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from driver import (
    ACTUAL,
    META,
    AS_LIMIT,
    EXPECTED,
    HERE,
    LIMIT,
    MIB,
    ORDERS,
    PLAN,
    RESERVE,
    STREAMS,
    pin,
    reference,
    table,
)

CORE = "d62bab4206cbf2f21fbc457e77f9dd97784c6acf82ea6228f161e9ee2650fa88"
FILES = {
    "registration.json",
    "pack.tsv",
    "pack.err",
    "storage.json",
    "encoded.json",
    "audit.err",
    "streams.tsv",
    "orders.json",
}


def charge(x):
    return 8 * ((x + 63) // 64)


def h(d, t):
    if t == 0:
        return 0
    m, big = sorted((d, t))
    shift = (big // m).bit_length() - 1
    return m * (1 + shift) + (big >> shift)


def report(plan, receipt):
    parts = Counter(directory=32 * (1 + len(plan)))
    mode = {k: Counter() for k in "FHI"}
    encoder = decoder = 0
    for i, (p, r) in enumerate(zip(plan, receipt, strict=True)):
        assert i == p["i"] and all(
            p[k] == r[k] for k in ("i", "p", "n", "mode", "b", "R")
        )
        n, g, b, step, k, hot = (p[key] for key in ("n", "g", "b", "R", "mode", "hot"))
        q = 1 + ((n - 1) >> b)
        bound = h(n, g * (q - 1))
        if g > 3:
            bound = min(bound, h(hot, 3 * (q - 1)) + h(n - hot, (g - 3) * (q - 1)))
        assert g * h(1, q - 1) <= r["hist_bits"] <= bound, ("histogram", i)
        groups = (g - 1) // step
        a = Counter(
            axes=p["axes"],
            prior_fixed=128,
            descriptor=64,
            hist_bytes=charge(r["hist_bits"]),
            walk=8 * groups,
            samples=charge({"H": 32 * (q - 1), "I": (b + 1) * groups * q, "F": 0}[k]),
            main=charge(n * {"I": b, "F": (g - 1).bit_length(), "H": 2}[k]),
            tail=charge((n - hot) * (g - 4).bit_length()) if k == "H" else 0,
        )
        assert all(
            a[key] == r[key]
            for key in ("samples", "walk", "hist_bytes", "main", "tail")
        )
        size = sum(a.values())
        assert (
            size == r["actual"] <= p["frame_max"]
            and p["source"] + RESERVE == r["charged"]
        )
        encoder = max(encoder, r["charged"])
        decoder = max(decoder, size + 4 * n + 4 * g + RESERVE)
        parts.update(a)
        mode[k].update(frames=1, triples=n, bytes=size)
    assert max(encoder, decoder) <= LIMIT
    return dict(
        bytes=sum(parts.values()),
        components=parts,
        modes=mode,
        charge_pack=encoder,
        charge_audit=decoder,
        triples=sum(p["n"] for p in plan),
        frames=len(plan),
    )


def read(path):
    data = path.read_text()
    parsed = json.loads(data)
    assert json.dumps(parsed, indent=2, sort_keys=True) + "\n" == data, path
    return parsed


def check(public, folder, root):
    pin(HERE / "SHA256SUMS", CORE)
    plan, _ = reference(public)
    receipt = read(pin(folder / "verified.json", root, 65536))
    hashes = receipt["hashes"]
    assert set(hashes) == FILES
    for name in FILES:
        pin(folder / name, hashes[name])
    assert hashes["pack.err"] == hashes["audit.err"] == hashlib.sha256().hexdigest()
    assert hashes["streams.tsv"] == STREAMS and hashes["orders.json"] == ORDERS
    reg = read(folder / "registration.json")
    assert (
        reg["expected"] == EXPECTED and reg["plan"] == PLAN and reg["package"] == CORE
    )
    assert all(
        len(bytes.fromhex(reg[k])) == 32 for k in ("exe", "toolchain", "binary_tests")
    )
    stats = report(plan, table(folder / "pack.tsv", ACTUAL))
    assert stats == read(folder / "storage.json")
    assert stats["bytes"] == receipt["bytes"] <= 4 * EXPECTED["rows"]
    assert receipt["orders"] == read(folder / "orders.json")
    assert len(bytes.fromhex(receipt["image_sha256"])) == 32
    assert read(folder / "encoded.json") == dict(
        image=receipt["image_sha256"],
        pack=hashes["pack.tsv"],
        storage=hashes["storage.json"],
    )
    assert (
        stats["bytes"] + sum((folder / name).stat().st_size for name in FILES)
        == receipt["artifacts_before_receipt_bytes"]
    )
    rss = receipt["rss"]
    assert rss["child_as_limit"] in (None, AS_LIMIT)
    assert 0 < rss["parent"] + rss["max_child"] == rss["combined_upper"] <= 3584 * MIB
    return stats


def tiny():
    d = HERE / "tiny"
    plan = table(d / "plan.tsv", META)
    records = table(d / "pack.tsv", ACTUAL)
    assert report(plan, records) == read(d / "passed.json")["summary"]
    for idx, key, value in [
        (5, "actual", 0),
        (0, "p", 1),
        (7, "hist_bits", 0),
        (1, "samples", 0),
        (2, "charged", 1),
    ]:
        changed = records.copy()
        changed[idx] = {**records[idx], key: value}
        try:
            report(plan, changed)
        except AssertionError:
            continue
        raise AssertionError((idx, key, "false admission"))


if __name__ == "__main__":
    tiny()
    if len(sys.argv) == 1:
        print("Tiny receipt and five mutations passed.")
    elif len(sys.argv) == 4:
        stats = check(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
        print(json.dumps(stats, indent=2, sort_keys=True))
    else:
        raise SystemExit("use receipt.py [CENSUS_PUBLIC RESULT VERIFIED_JSON_SHA256]")
