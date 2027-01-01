from pathlib import Path
import importlib.util
import re
from statistics import median

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "layout", ROOT.parent / "embedded-bridge-layout-01" / "verify.py"
)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
prior = v.reference(v.ROOT, v.EXTRA)
base = v.reference(v.PREV, [435, 151])
pairs = v.reference(ROOT, [344, 345, 147])
a = {**prior, **base, **pairs}
cold = [
    (direction + str(i), nums, ["both", "either"], 1)
    for direction, nums in [
        ("forward", [344, 354, 345, 356]),
        ("reverse", [354, 344, 356, 345]),
    ]
    for i in range(2)
]
for name, nums, modes, n in [
    ("trace", [344, 354, 345, 356], ["both", "sparse", "low", "either"], 1),
    ("small", [344, 354, 345, 356], ["both", "sparse", "low", "either"], 4),
    ("large", [147, 151], ["both", "either"], 1),
    *cold,
]:
    rows = v.reader(ROOT / (name + ".tsv"))
    v.require(len(rows) == len(nums) * len(modes) * n, name)
    for i, r in enumerate(rows):
        req, pos = divmod(i, len(modes))
        trial, j = divmod(req, len(nums))
        key = "multiple_bgps/" + str(nums[j])
        offset = int(name[-1]) if name.startswith(("forward", "reverse")) else trial
        m = modes[(pos + offset + j) % len(modes)]
        v.require(
            (r["trial"], r["pos"], r["mode"], r["key"])
            == (str(trial), str(pos), m + "-4096", key),
            r,
        )
        v.verify_row(r, a[key])
        v.require(int(r["ns"]) <= 120000000000, r)
    for m in modes:
        log, rss = v.trace(name + "-" + m + "-4096", ROOT)
        if name == "trace":
            counts = [
                tuple(map(int, values))
                for values in re.findall(
                    r"^centers rows=(\d+) used=(\d+) paid=(\d+) replays=(\d+)$",
                    log,
                    re.M,
                )
            ]
            expected = {
                "both": [],
                "sparse": [(0, 0, 0, 0)] * 4,
                "low": [
                    (13131, 43274, 43378, 0),
                    (26262, 86548, 86756, 0),
                    (34868, 118799, 119111, 0),
                    (43474, 151050, 151466, 0),
                ],
                "either": [
                    (13131, 43274, 43378, 0),
                    (13131, 43274, 43378, 1),
                    (21737, 75525, 75733, 1),
                    (21737, 75525, 75733, 2),
                ],
            }
            v.require(counts == expected[m], (m, counts))
            peaks = list(map(int, re.findall(r"^publish peak=(\d+)$", log, re.M)))
            v.require(
                peaks
                == {
                    "both": [],
                    "sparse": [0] * 4,
                    "low": [111434, 154812, 187167, 219522],
                    "either": [111434, 111434, 143789, 143789],
                }[m],
                m,
            )
        data = [r for r in rows if r["mode"] == m + "-4096"]
        print(
            name,
            m,
            round(sum(int(r["ns"]) for r in data) / 1e6, 3),
            rss,
            max(int(r["peak"]) for r in data),
        )
        if name.startswith(("forward", "reverse")):
            print(
                "builders ms",
                round(sum(int(r["ns"]) for r in data[::2]) / 1e6, 3),
                "followers ms",
                round(sum(int(r["ns"]) for r in data[1::2]) / 1e6, 3),
            )
        for num in nums:
            ns = [int(r["ns"]) for r in data if r["key"] == "multiple_bgps/" + str(num)]
            print(
                num,
                round(ns[0] / 1e6, 3),
                round(median(ns[1:]) / 1e6, 3) if n > 1 else "-",
            )
