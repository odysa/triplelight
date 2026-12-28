"""Exploratory window deletion QA. Run beside replay.py with python3 -B window_qa.py.

Window = (first, last, remaining_A_ns, remaining_B_ns, remaining_pairs).
One-based inclusive bounds use all assignments. A hole contributes no clock.
Find both optima for each exact width and each maximum width. Ties use the
earliest (first,last). The ns objective maximizes deleted A minus B, including
negative savings. The ratio objective minimizes residual A/B for B positive.
"""

from itertools import product
import json

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay


def better(x, y, ratio):
    if x is None or y is None:
        return x or y
    d = x[2] * y[3] - y[2] * x[3] if ratio else (x[2] - x[3]) - (y[2] - y[3])
    return x if d < 0 or (d == 0 and x[:2] <= y[:2]) else y


def sweep(clocks):
    a, b, m = [0], [0], [0]
    for cell in clocks:
        x, y = (0, 0) if cell is None else cell
        if type(x) is not int or type(y) is not int or min(x, y) < 0:
            raise ValueError("invalid clock")
        a.append(a[-1] + x)
        b.append(b[-1] + y)
        m.append(m[-1] + (cell is not None))
    saved = ratio = None
    n = len(clocks)
    for w in range(1, n + 1):
        s = r = None
        missing = 0
        for i in range(n + 1 - w):
            j = i + w
            x, y = a[-1] - a[j] + a[i], b[-1] - b[j] + b[i]
            # i increases, so equal objectives keep the current exact-width winner.
            if s is None or x - y < s[2] - s[3]:
                s = (i + 1, j, x, y, m[-1] - m[j] + m[i])
            if y == 0:
                missing += 1
            elif r is None or x * r[3] < y * r[2]:
                r = (i + 1, j, x, y, m[-1] - m[j] + m[i])
        saved, ratio = better(saved, s, False), better(ratio, r, True)
        yield w, (s, r), (saved, ratio), missing


def brute(clocks, w, capped):
    windows = []
    for i in range(len(clocks)):
        for j in range(i + 1, len(clocks) + 1):
            if j - i == w or (capped and j - i < w):
                keep = [v for v in clocks[:i] + clocks[j:] if v is not None]
                windows.append(
                    (
                        i + 1,
                        j,
                        sum(x for x, _ in keep),
                        sum(y for _, y in keep),
                        len(keep),
                    )
                )
    # An independent common denominator is cheap on these tiny rosters.
    defined = [v for v in windows if v[3]]
    scale = 1
    for v in defined:
        scale *= v[3]
    s = min(windows, key=lambda v: v[2] - v[3])
    r = min(defined, key=lambda v: v[2] * (scale // v[3]), default=None)
    return (s, r), len(windows) - len(defined)


def controls():
    big = 10**35
    tricky = (
        ((big + 2, big + 1), (big + 1, big)),  # Equal ns gains, distinct ratios.
        ((11, 8), None, (102, 98)),  # Larger saving leaves higher ratio.
        ((10, 0), None, (5, 0)),  # All ratios undefined.
    )

    def check(c):
        for w, exact, cap, missing in sweep(c):
            if (exact, missing) != brute(c, w, False) or cap != brute(c, w, True)[0]:
                raise ValueError((c, w))

    for c in product((None, (0, 0), (0, 1), (2, 0), (4, 2)), repeat=4):
        check(c)
    for c in tricky:
        check(c)


def different(s, r):
    return int(bool(s[3]) and s[2] * r[3] > r[2] * s[3])


def summarize(clocks):
    undefined = exact_gap = cap_gap = exact_b_zero = cap_b_zero = 0
    at_ten = first = None
    for w, exact, cap, missing in sweep(clocks):
        undefined += missing
        exact_b_zero += exact[0][3] == 0
        cap_b_zero += cap[0][3] == 0
        exact_gap += different(*exact)
        cap_gap += different(*cap)
        if w == 10:
            at_ten = cap
        if first is None and cap[1] and cap[1][2] <= cap[1][3]:
            first = (w, cap[1])
    return dict(
        undefined=undefined,
        exact_gap=exact_gap,
        cap_gap=cap_gap,
        exact_ns_winner_undefined=exact_b_zero,
        cap_ns_winner_undefined=cap_b_zero,
        cap10=at_ten,
        first_at_or_below_one=first,
    )


def verify():
    controls()
    archive, records = replay.read()
    series = {v["name"]: v["samples"] for v in archive["series"]}
    output = {}
    for name, expected in EXPECTED.items():
        api, arms = name.split("-")
        left, right = [series[f"full-{a}-{api}"] for a in arms]
        clocks = []
        for i, (a, b) in enumerate(zip(left, right, strict=True), 1):
            if a[0] != i or b[0] != i:
                raise ValueError("roster order")
            clocks.append((a[5], b[5]) if a[2] == b[2] == "match" else None)
        if (
            len(clocks) != 2658
            or len(records) != 2658
            or clocks.count(None) != 2658 - 1236
        ):
            raise ValueError("pair coverage")
        totals = [sum(c[j] for c in clocks if c) for j in (0, 1)]
        v = summarize(clocks)
        actual = [
            *totals,
            v["undefined"],
            v["exact_gap"],
            v["cap_gap"],
            *v["cap10"],
            *v["first_at_or_below_one"],
        ]
        if actual != expected:
            raise ValueError((name, actual))
        output[name] = dict(v, total_ns=totals)
    return output


# Independent BigInt anchors. Each row holds A, B, undefined count, exact and
# capped strict gap counts, both cap-10 winners, then first cap and ratio <= 1.
EXPECTED = {
    "ids-MS": [
        398805836205,
        350858183223,
        4,
        2202,
        2309,
        (596, 602, 387031608871, 349351464244, 1232),
        (596, 598, 387391122964, 349693740470, 1234),
        2562,
        (45, 2606, 820350678, 842080793, 39),
    ],
    "ids-NS": [
        392208674117,
        350858183223,
        4,
        2196,
        2495,
        (596, 599, 381501653075, 349542035109, 1233),
        (596, 597, 381671257423, 349707732429, 1235),
        2556,
        (37, 2592, 879201053, 883432973, 45),
    ],
    "ids-MN": [
        398805836205,
        392208674117,
        4,
        682,
        525,
        (1165, 1174, 342302398514, 337522556353, 1232),
        (1164, 1173, 396841202930, 391801883296, 1232),
        1095,
        (80, 1174, 150142355359, 150381565591, 708),
    ],
    "http-MS": [
        352207108601,
        319741670564,
        4,
        798,
        1610,
        (589, 598, 341243552908, 318749460156, 1231),
        (588, 597, 341330534720, 318835633283, 1231),
        1717,
        (587, 2303, 142127211194, 147291240700, 455),
    ],
    "http-NS": [
        361183298528,
        319741670564,
        4,
        1736,
        2148,
        (588, 597, 350194514540, 318835633283, 1231),
        (588, 597, 350194514540, 318835633283, 1231),
        1813,
        (491, 2303, 102095892607, 103066859779, 400),
    ],
    "http-MN": [
        352207108601,
        361183298528,
        4,
        1884,
        2650,
        (2302, 2309, 342158677481, 351604892537, 1231),
        (73, 82, 325876304305, 335131948924, 1229),
        1,
        (80, 80, 326096025262, 335343075574, 1235),
    ],
}

if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True, indent=2))
