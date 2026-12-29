"""Generate the family certificate from fragments, independently of replay."""

import json
import sys


def build(capacity, copies):
    assert copies >= 2 and capacity >= 4 and capacity % 2 == 0
    r = (capacity - 2) // 2
    pads = [f"F{i}" for i in range(r)]
    raw, lengths, requests, rows, joins = [], [], [], [], []
    # Each line contains an initial and final batch around a padding layer.
    skeleton = [
        (("Zab",), ()),
        (("Zab",), ("Ya",)),
        (("Yb", "Zab"), ("Xa",)),
        (("Xb", "Xab"), ("Yab", "Ya")),
        (("Yb",), ("Pab", "Uab", "Vab", "Xa")),
        (("Xb", "Pab", "Ya"), ()),
        (("Yb", "Yab", "Xab"), ("Ua",)),
        (("Ub",), ("Va",)),
        (("Vb",), ()),
    ]

    def emit(parts, j, t):
        before = len(raw)
        seen = {}
        for name, shape in parts:
            for side in shape:
                word = name + side
                raw.extend([word] * (64 if side == "a" else 1))
                seen[word] = None
        lengths.append(len(raw) - before)
        requests.extend((word, j, t) for word in seen)

    for j in range(copies):
        ends = []
        for t, (first, last) in enumerate(skeleton):
            count = min(5, r) if t == 0 else 0
            initial = [(s[0] + str(j), s[1:]) for s in first]
            emit(initial + [(c, "ab") for c in pads[:count]], j, t)
            if t not in (5, 8):
                for start in range(count, r, 7):
                    emit([(c, "ab") for c in pads[start : start + 7]], j, t)
            if last:
                emit([(s[0] + str(j), s[1:]) for s in last], j, t)
            ends.append(len(lengths) - 1)
        rows.append(
            {
                "gaps": [ends[t] for t in (1, 3, 4, 5)],
                "fillers": [],
                "choices": [],
                "rhs": [1 + r, 2 + 3 * r, 1 + 2 * r],
            }
        )
        joins.append(ends[-1])
    events = []
    for i in range(0, len(raw), 65):
        name = raw[i][:-1]
        assert raw[i : i + 65] == [name + "a"] * 64 + [name + "b"]
        events.append(name)

    previous, fixed = {}, []
    variations = {
        key: [] for key in ("P", "X", "Y", "Xa", "Yb", "Ua", "Ub", "Va", "Vb")
    }
    for dest, (word, _, _) in enumerate(requests):
        src = previous.get(word)
        previous[word] = dest
        if src is None:
            continue
        _, j, t = requests[src]
        col, side = word[0], word[-1]
        key = col + side
        if col in "FZ" or (key in ("Xa", "Yb") and t in (2, 3)):
            fixed.append(src)
        if t == 1 and key == "Ya":
            rows[j]["early"] = src
        if col in "PXY" and t >= 4:
            variations[col].append(src)
        if t == 4:
            if key == "Fa":
                rows[j]["fillers"].append(src)
            if key in ("Xa", "Yb", "Ua", "Ub", "Va", "Vb"):
                rows[j]["choices"].append(src)
                variations[key].append(src)

    def add(*keys):
        return sorted(e for key in keys for e in variations[key])

    tail = [add("Xa", "Yb"), add("Ua", "Va"), add("Ub", "Vb")]
    return {
        "capacity": capacity,
        "events": events,
        "lengths": lengths,
        "joins": joins[:-1],
        "rows": rows,
        "fixed": sorted(fixed),
        "primary": [add("P"), add("X", "Y")] * 2 + tail,
        "alternative": [add("P", "X"), add("Y")] * 2 + tail,
    }


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 1:
        raise SystemExit("use python3 -IBS -Werror generate.py")
    for k, n in ((4, 2), (64, 2), (64, 4)):
        print(json.dumps(build(k, n), sort_keys=True, separators=(",", ":")))
