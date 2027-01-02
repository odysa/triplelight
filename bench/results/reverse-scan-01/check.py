"""Reconcile all scans with the checked independent-census packets."""

import gzip
import json
from pathlib import Path
from statistics import median

if not __debug__:
    raise RuntimeError("enable assertions")


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()))


base = Path("../reverse-nibble-01")
small = load(base / "events.json.gz")
large = load(base / "expanded.json.gz")
for variant in ["third", "fourth", "fifth", "confirm", "wide"]:
    wider = variant == "wide"
    for scale in ["100m"] if wider else ["1m", "100m"]:
        data = load(Path(variant) / (scale + ".json.gz"))
        for arm in ["D-lists", "D-nibble"]:
            d = data[arm]
            if wider:
                ref = large[scale][arm]["proof"]
                assert (
                    d["sha"] == (Path("wide") / (arm + ".sha256")).read_text().strip()
                )
            else:
                r = small[scale][arm]
                assert d["sha"] == r["sha256"]
                ref = r["proof"]["rows"]
            assert [j for j, _ in d["proof"]] == [0, 1]
            assert [j for j, _ in d["passes"]] == [
                0,
                1,
                1,
                0,
                1,
                0,
                0,
                1,
                1,
                0,
                0,
                1,
                0,
                1,
                1,
                0,
            ]
            samples = [[], []]
            for kind in ["proof", "passes"]:
                for j, packet in d[kind]:
                    assert packet[0]["engine"] == arm and packet[0]["proof"] == (
                        kind == "proof"
                    )
                    assert packet[0]["size"] == ref[0]["size"]
                    for row, other in zip(packet[1:], ref[1:], strict=True):
                        for key in [
                            "slot",
                            "rows",
                            "fold",
                            "scalar",
                            "decoded",
                            "read_bytes",
                        ] + (["sha256", "extra"] if kind == "proof" else []):
                            assert row[key] == other[key], (variant, scale, arm, j, key)
                    if kind == "passes":
                        samples[j].append(sum(row["ns"] for row in packet[1:]))
            gains = [100 * (1 - b / a) for a, b in zip(*samples, strict=True)]
            print(
                variant,
                scale,
                arm,
                *[round(median(s) / 1e6, 4) for s in samples],
                sum(x > 0 for x in gains),
                round(median(gains), 2),
            )
