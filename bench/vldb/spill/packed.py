"""Frozen byte and status predictions for query-local spill representations."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "results/runtime-accounting/stream"
COLUMNS = ("case", "codec", "stream", "ids", "limit", "status", "rows", "spill")


def payload(count, width, codec, case):
    if codec == "raw":
        return count*(width+1)*8
    # At most twelve scratch IDs on the packed small-term panels. Rotating
    # the four-bit tag makes all of those fit in the low byte. The marker
    # shares three bits with the shifted input ordinal.
    minimum = 1
    if case == "short":
        minimum = 8 if codec == "tag" else 2
    if case == "full":
        minimum = 8
    return (width+1)*sum(max(minimum, (i.bit_length()+10)//8) for i in range(count))


def forecast():
    for codec in ("raw", "tag", "typed"):
        for ids in (0, 1):
            for case in ("left", "right"):
                for stream in (0, 1):
                    size = sum(payload(n, 2, codec, case) for n in (4097, 3))
                    status = "ok" if stream else "limit"
                    yield case, codec, stream, ids, 168 << 10, status, 3*stream, size
            for case in ("sort", "short", "full", "group"):
                width = 4 if case == "group" else 2
                size = payload(2053, width, codec, case)
                rows = 1 if case == "group" else 2053
                yield case, codec, 0, ids, 1 << 20, "ok", rows, size
        for limit in (64, 128, 512):
            for stream in (0, 1):
                status, rows = ("limit", 0) if limit == 64 else ("ok", 48*48)
                size = 2*payload(48, 2, codec, "dense")
                yield "dense", codec, stream, 0, limit << 10, status, rows, size


if __name__ == "__main__":
    print(*COLUMNS, sep="\t")
    for trial in forecast():
        print(*trial, sep="\t")
