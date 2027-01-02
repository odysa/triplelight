"""Check answer cardinalities, footprint and paired observations."""

import statistics
import zipfile
import re

if not __debug__:
    raise RuntimeError("enable assertions")
median = statistics.median
for layout in ["plain", "compact"]:
    for domain in ["ordered", "100000", "1000"]:
        print(layout, domain)
        with zipfile.ZipFile(layout + domain + ".zip") as archive:

            def read(name):
                return archive.read(name).decode()

            for stride in [0, 10000, 100, 2, 1]:
                extra = 0
                if stride:
                    count = 100000 // stride
                    terms = (
                        len({i % int(domain) for i in range(0, 100000, stride)})
                        if domain != "ordered"
                        else count
                    )
                    extra = (
                        24 + 8 * count
                        if layout == "plain"
                        else 32 + min(8 * count, 16 * terms)
                    )
                print("stride", stride, "extra", extra)
                for mode in ["split", "rank"]:
                    runs = []
                    for trial in range(1, 5):
                        stem = f"{stride}-{trial}-{mode}"
                        meta = read(stem + ".log")
                        rss = int(
                            re.search(r"(\d+)\s+maximum resident set size", meta)[1]
                        )
                        if mode == "rank":
                            assert int(re.search(r"rank_bytes (\d+)", meta)[1]) == extra
                        times = []
                        builds = set()
                        peaks = []
                        for i, line in enumerate(read(stem + ".csv").splitlines()):
                            variant, *cols = line.split(",")
                            n, e, r, b, t, m, c = map(int, cols)
                            assert (variant, n, e, r, c) == (
                                mode,
                                100000,
                                stride,
                                i,
                                50000,
                            )
                            assert t > 0 and b > 0
                            builds.add(b)
                            times.append(t)
                            peaks.append(m)
                        assert len(builds) == 1 and len(times) == 9
                        runs.append(
                            (
                                b / 1e6,
                                times[0] / 1e3,
                                median(times[1:]) / 1e3,
                                max(peaks),
                                rss,
                            )
                        )
                    print(mode, *[round(median(v), 3) for v in zip(*runs)])
