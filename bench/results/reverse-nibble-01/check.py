"""Check image prices, charge bounds and every archived operation."""

import gzip
import json
from pathlib import Path
import statistics
from panel import requests

if not __debug__:
    raise RuntimeError("run with assertions")

base = Path("../reverse-cap-01")
old = json.loads(gzip.decompress((base / "runs.json.gz").read_bytes()))
pins = {
    name: sha
    for sha, name in (
        line.split() for line in (base / "images.sha256").read_text().splitlines()
    )
}


images = {}
for folder in [Path("initial"), Path(".")]:
    print("round", folder)
    data = json.loads(gzip.decompress((folder / "events.json.gz").read_bytes()))
    assert data["denied"][0].endswith(
        '3/2 cap requires 143141 bytes, available 143140" }'
    )

    for scale, count in [("1m", 1000000), ("100m", 100000000)]:
        packet = data[scale]
        oracle = data["oracle"][scale]
        assert oracle == old[scale + "-more"]["oracle"]
        expected = list(requests(oracle))
        assert len(expected) == 32 and packet["queries"] == [q for q, _, _ in expected]
        control = packet["D-lists"]
        assert control["sha256"] == pins[scale + "-more.img"]
        print(scale)
        for arm in ("D-lists", "D-nibble"):
            run = packet[arm]
            assert images.setdefault((scale, arm), run["sha256"]) == run["sha256"]
            assert len(bytes.fromhex(run["sha256"])) == 32
            (build,) = run["build"]["rows"]
            size = build["size"]
            cert = json.loads(run["build"]["log"][0])
            costs = cert["costs"]
            assert build["engine"] == arm and build["input_rows"] == count
            assert size["total"] == sum(
                size[k] for k in ["framing", "navigation", "payload", "replicas"]
            )
            assert cert["budget"] == (size["total"] - cert["bytes"]) // 25
            assert cert["bytes"] == size["replicas"] + 48 <= cert["budget"]
            assert cert["stride"] == count // 200 and cert["selected"] == [True] * 4
            assert cert["lookup"] == 48 and cert["forced"] == 4
            assert cert["bytes"] == 48 + sum(c["wire"] for c in costs)
            prices = []
            for c, (p, o, answers) in zip(costs, oracle, strict=True):
                assert c["key"] == [p, o] and c["rows"] == answers[0][0]
                price = c["wire"] - 40 + 8 + c.get("repeated", 0)
                assert 2 * c["shared"] > 3 * price and 2 * (price + 48) <= 3 * price
                prices.append(price)
            proof = run["proof"]["rows"]
            assert len(run["time"]) == 4
            packets = []
            for t, event in enumerate([run["proof"], *run["time"]]):
                header, *rows = event["rows"]
                assert header["proof"] == (t == 0) and header["size"] == size
                assert header["engine"] == arm and header["queries"] == len(expected)
                for i, (row, (_, answer, scalar)) in enumerate(
                    zip(rows, expected, strict=True)
                ):
                    assert (
                        row["slot"] == i
                        and row["scalar"] == scalar
                        and row["rows"] == answer[0]
                    )
                    if not t:
                        assert row["sha256"] == answer[1]
                    baseline = control["proof"]["rows"][i + 1]
                    assert (
                        row["fold"] == baseline["fold"]
                        and row["decoded"] == baseline["decoded"]
                    )
                    assert (
                        row["read_bytes"]
                        == proof[i + 1]["read_bytes"]
                        <= baseline["read_bytes"]
                    )
                    if i % 4 == 0:
                        assert row["read_bytes"] == prices[i // 8] + 48
                if t:
                    packets.append([sum(r["ns"] for r in rows[j::4]) for j in range(4)])
            print(
                arm,
                "image",
                size["total"],
                "B/row",
                round(size["total"] / count, 6),
                "side",
                cert["bytes"],
                "repeated",
                sum(c.get("repeated", 0) for c in costs),
            )
            print(
                "build M/s",
                round(count * 1e3 / build["build_ns"], 4),
                "wall",
                run["build"]["wall"],
                "rss",
                run["build"]["rss"],
            )
            print(
                "nominal bytes",
                *[sum(r["read_bytes"] for r in proof[j + 1 :: 4]) for j in range(4)],
            )
            print(
                "packet ms",
                *[round(sum(v) / 1e6, 4) for v in packets],
                "median",
                round(statistics.median(map(sum, packets)) / 1e6, 4),
            )
            print("median ns by kind", *[statistics.median(c) for c in zip(*packets)])

print("expanded")
expanded = json.loads(gzip.decompress(Path("expanded.json.gz").read_bytes()))
for scale, n, k in [("1m", 1_000_000, 21), ("100m", 100_000_000, 22)]:
    panel = expanded[scale]
    truth = panel["oracle"]
    assert len(truth) == k
    assert [r for r in truth if r[2][0][0] >= n // 200] == data["oracle"][scale]
    expected = list(requests(truth))
    print(scale, "keys", k, "subjects", sum(r[2][0][0] for r in truth))
    for arm in ("D-lists", "D-nibble"):
        expanded_run = panel[arm]
        if scale == "1m" and arm == "D-lists":
            assert expanded_run["error"].endswith(
                '3/2 cap requires 370632 bytes, available 275803" }'
            )
            print(arm, "refused", 370632, 275803)
            continue
        build = expanded_run["build"]
        cert = expanded_run["cert"]
        size = build["size"]
        assert build["input_rows"] == n and build["engine"] == arm
        assert cert["budget"] == (size["total"] - cert["bytes"]) // 25
        assert cert["stride"] == n // 1000 and cert["forced"] == k
        assert cert["bytes"] == 48 + size["replicas"] <= cert["budget"]
        assert cert["selected"] == [True] * k and cert["lookup"] == 96
        assert cert["bytes"] == 48 + sum(c["wire"] for c in cert["costs"])
        prices = []
        for c, (p, o, answers) in zip(cert["costs"], truth, strict=True):
            assert c["key"] == [p, o] and c["rows"] == answers[0][0] >= n // 1000
            price = c["wire"] - 32 + c.get("repeated", 0)
            assert 2 * c["shared"] > 3 * price >= 2 * (price + 96)
            prices.append(price)
        header, *rows = expanded_run["proof"]
        assert header["proof"] and header["engine"] == arm and header["size"] == size
        assert header["queries"] == len(expected)
        for i, (row, (_, answer, scalar)) in enumerate(
            zip(rows, expected, strict=True)
        ):
            assert row["slot"] == i and row["scalar"] == scalar
            assert [row["rows"], row["sha256"]] == answer
            if i % 4 == 0:
                assert row["read_bytes"] == prices[i // 8] + 96
            if scale == "100m":
                assert (
                    row["read_bytes"] <= panel["D-lists"]["proof"][i + 1]["read_bytes"]
                )
        print(
            arm, "side", cert["bytes"], "budget", cert["budget"], "verified", len(rows)
        )
