"""Reconstruct all registered comparisons and query-deletion diagnostics from public clocks."""
from hashlib import sha256
from itertools import product
import json
from math import fsum, isclose, isfinite, log, prod

ARMS = dict(S="stock", O="offsets", D="scalar", H="sham", F="fold", G="group", C="cuts", B="both")
PAIRS = "BS BO BD OS DO HD FD GD CD GF BG BC".split()
SIZES = {"counts": 280, "mini": 36}
FOCUS = {"counts": ("165",), "mini": ("16", "22")}
LEADS = ("embedded", "http", "http", "embedded") * 2
ORDER = "OHSCFDGB BGDFCSHO CDHBOGSF FSGOBHDC GFBSDOCH HCODSBFG SOFHGCBD DBCGHFOS".split()
AXES = (("cold", "reopen"), ("embedded", "http"), ("fresh", "repeat"))
HEADER = ("suite condition api pass candidate control block first_api ordinal id "
          "candidate_ns control_ns delta_ns").replace(" ", "\t") + "\n"
BLOCKS = range(8)


def need(ok, what):
    if not ok:
        raise ValueError(what)


def match(x, y):
    need(isclose(x, y, rel_tol=1e-12), "derived statistic differs")


def read_cell(rows, label, orders):
    """The repeated uses of each assigned clock must be identical."""
    n = SIZES[label[0]]
    frames = {arm: [{} for _ in BLOCKS] for arm in ARMS}
    roster = [str(i) for i in range(n)]
    for a, b in PAIRS:
        for k, lead in enumerate(LEADS):
            expected = [*label, ARMS[a], ARMS[b], str(k), lead]
            ids = []
            for i in range(n):
                raw = next(rows, "")
                need(raw.endswith("\n"), "short export")
                fields = raw[:-1].split("\t")
                need(len(fields) == 13 and fields[:8] == expected and fields[8] == str(i), "pair order")
                q = fields[9]
                x, y, delta = map(int, fields[10:])
                need(fields[10:] == list(map(str, (x, y, delta))) and 0 < min(x, y) <= max(x, y) < 2**63
                     and x - y == delta, "clock or delta")
                ids.append(q)
                for arm, t in ((a, x), (b, y)):
                    need(frames[arm][k].setdefault(q, t) == t, "reused clock differs")
            need(set(ids) == set(roster) and (k != 0 or ids == roster), "public case labels")
            need(orders.setdefault(k, ids) == ids, "query order differs")
            if k % 2:
                need(ids == orders[k - 1][::-1], "mirrored order")
    return frames


def gm(nums, dens):
    """Keep block sums separate. Use floating point only for the last division and root."""
    return (prod(nums) / prod(dens))**(1 / len(nums))


def contributions(x, y, fx, fy):
    """Partition the change in the geometric mean into signed percentage points."""
    def scale(r):
        return 1.0 if r == 1 else (r - 1) / log(r)

    ratio = gm(x, y)
    weights = [100 * scale(ratio) / (len(x) * b * scale(a / b))
               for a, b in zip(x, y, strict=True)]
    focus = fsum(w * (a - b) for w, a, b in zip(weights, fx, fy, strict=True))
    rest = fsum(w * ((u - a) - (v - b)) for w, u, v, a, b in zip(weights, x, y, fx, fy, strict=True))
    need(isclose(focus + rest, 100 * (ratio - 1), abs_tol=1e-10), "decomposition")
    return focus, rest


def estimate(lhs, rhs, focus, earlier):
    """Derive every split from the same eight pairs of ordered label-to-time mappings."""
    need(len(lhs) == len(rhs) == 8, "paired blocks")
    x, y = ([sum(u.values()) for u in side] for side in (lhs, rhs))
    ratio = gm(x, y)

    def subset(indices):
        return gm([x[k] for k in indices], [y[k] for k in indices])

    def split(mask):
        return [subset([k for k in BLOCKS if mask[k] == flag]) for flag in (True, False)]

    def selected(keys):
        return [[sum(u[q] for q in keys) for u in side] for side in (lhs, rhs)]

    def without(a, b):
        return [v - z for v, z in zip(x, a)], [v - z for v, z in zip(y, b)]

    fx, fy = selected(focus)
    first_x, first_y = ([next(iter(u.values())) for u in side] for side in (lhs, rhs))
    launch = split(earlier)
    lead = split([q == "embedded" for q in LEADS])
    forward, reverse = split([k % 2 == 0 for k in BLOCKS])
    omit_pair = [subset([k for k in BLOCKS if k // 2 != i]) for i in range(4)]
    other_max = max(*launch, *lead, forward, reverse, *omit_pair)
    cases = {}
    losses = []
    flips = slower = 0
    # Compare integer products, so strict flips exclude ties even close to one.
    whole = prod(x) - prod(y)
    for q in lhs[0]:
        a, b = selected([q])
        shifts = [u - v for u, v in zip(a, b)]
        losses.extend((v, q, k) for k, v in enumerate(shifts))
        slower += sum(shifts) > 0
        u, v = without(a, b)
        flips += (prod(u) - prod(v)) * whole < 0
        cases[q] = dict(delta=sum(shifts), gm=gm(a, b), omit=gm(u, v))
    worst = min(cases, key=lambda q: (-cases[q]["delta"], int(q)))
    worst_call = max(losses, key=lambda z: (z[0], -int(z[1]), -z[2]))
    low, high = (min(cases, key=lambda q: (s * cases[q]["omit"], int(q))) for s in (1, -1))
    return dict(gm=ratio, totals=list(zip(x, y)), max_split=other_max, launch=launch, lead=lead,
                delete_pairs=(min(omit_pair), max(omit_pair)),
                forward=forward, reverse=reverse, stable=ratio < 0.98 and other_max < 1,
                first=gm(first_x, first_y), later=gm(*without(first_x, first_y)),
                points=contributions(x, y, fx, fy), share=sum(fy) / sum(y),
                focus=gm(fx, fy), others=gm(*without(fx, fy)),
                fewer=[(q, cases[q]["omit"]) for q in (low, high)], flips=flips,
                targeted=[cases[q] for q in focus], worst=(worst, cases[worst]["delta"]),
                worst_call=worst_call, slower_calls=sum(v > 0 for v, _, _ in losses), slower_cases=slower,
                slower_blocks=sum(a > b for a, b in zip(x, y)), ties=sum(v == 0 for v, _, _ in losses))


def verify_cell(label, clocks, observed):
    suite = label[0]
    screen = observed["screen"]
    p99, serial = {}, {}
    for a, blocks in clocks.items():
        raw = sorted((t, q) for block in blocks for q, t in block.items())
        if suite == "counts":
            need({q for t, q in raw[-8:]} == set(FOCUS[suite]) and raw[-9][0] < raw[-8][0],
                 "dominant COUNT rank")
        p99[a] = raw[(99 * len(raw) + 99) // 100 - 1][0]
        serial[a] = 1e9 * len(raw) / sum(t for t, q in raw)
        by = observed["by_mode"][ARMS[a]]
        match(serial[a], by["serial_qps"])
        need(len(raw) == by["calls"] and sum(t for t, q in raw) == by["sum_ns"], "arm totals")
        for p in (50, 95, 99):
            rank = (p * len(raw) + 99) // 100
            need(raw[rank - 1][0] == by["latency_ns"][f"p{p}"], "nearest rank")
    cell = {}
    warnings = []
    for p in PAIRS:
        a, b = p
        name = ARMS[a] + "/" + ARMS[b]
        ref = observed["contrasts"][name]
        z = estimate(clocks[a], clocks[b], FOCUS[suite], [s.index(a) < s.index(b) for s in ORDER])
        need(z.pop("totals") == [(i["candidate_ns"], i["control_ns"]) for i in ref["blocks"]], "block totals")
        for k, record in enumerate(ref["blocks"]):
            need(record["block"] == k, "block number")
            match(record["candidate_ns"] / record["control_ns"], record["ratio"])
        match(z["gm"], ref["balanced_time_ratio"])
        for key, names, field in (("lead", ("embedded", "http"), "by_leading_api"),
                                ("launch", ("earlier", "later"), "order_splits")):
            for val, side in zip(z[key], names, strict=True):
                match(val, ref[field][side])
        for actual, expected in zip(z["delete_pairs"], ref["leave_mirror_pair_range"], strict=True):
            match(actual, expected)
        need(set(ref["targeted"]) == {"focus", "others", *FOCUS[suite]}, "public focus labels")
        for q, t in zip(FOCUS[suite], z["targeted"], strict=True):
            rec = ref["targeted"][q]
            match(t["gm"], rec["balanced_time_ratio"])
            need(t["delta"] == rec["candidate_ns"] - rec["control_ns"], "targeted difference")
        match(z["focus"], ref["targeted"]["focus"]["balanced_time_ratio"])
        match(z["others"], ref["targeted"]["others"]["balanced_time_ratio"])
        for k in ("slower_calls", "slower_cases", "slower_blocks", "ties", "forward", "reverse"):
            match(z[k], ref[k])
        if p in PAIRS[:3]:
            need(z["stable"] == screen["below_target_and_stable"][name], "primary screen")
        z["p99"] = p99[a] / p99[b]
        match(z["p99"], ref["pooled_latency_ratios"]["p99"])
        if z["p99"] > 1.1:
            warnings.append(name)
        cell[p] = z
    for k in ("gm", "focus", "others"):
        match(cell["BS"][k], cell["BO"][k] * cell["OS"][k])
        match(cell["BD"][k], cell["BG"][k] * cell["GF"][k] * cell["FD"][k])
        match(cell["BD"][k], cell["BC"][k] * cell["CD"][k])
    need(warnings == screen["p99_warnings"], "tail flags")
    need((not .98 <= cell["HD"]["gm"] <= 1.02) == screen["sham_outside_band"], "sham flag")
    match(cell["BG"]["gm"] / cell["CD"]["gm"], screen["group_cut_interaction"])
    cell["qps"] = serial
    return cell


def load(summary, pairs):
    data = json.loads(summary.read_bytes())
    need(data["ok"] is True and data["errors"] == [] and data["scheduled"] == 161792, "unaccepted study")
    metrics = data["metrics"]
    h = sha256()

    def lines(src):
        for line in src:
            h.update(line)
            yield line.decode("ascii")

    cells = {}
    with pairs.open("rb") as f:
        rows = lines(f)
        need(next(rows, None) == HEADER, "wrong header")
        for suite in SIZES:
            orders = {}
            for axis in product(*AXES):
                label = (suite, *axis)
                key = "/".join(label)
                clocks = read_cell(rows, label, orders)
                cells[key] = verify_cell(label, clocks, metrics["observations"][key])
        need(next(rows, None) is None and set(cells) == set(metrics["observations"]), "cell coverage")
    need(h.hexdigest() == metrics["pairs_sha256"], "pair commitment")
    launches = metrics["processes"]
    need(set(launches) == {k.rsplit("/", 1)[0] for k in cells}, "process coverage")
    for label, group in launches.items():
        need(set(group) == set(ARMS.values()), "process modes")
        for rec in group.values():
            need(rec["processes"] == 8 and rec["max_rss_B"] == rec["rss_B"]["p99"]
                 and isfinite(rec["lifecycle_qps"]) and rec["lifecycle_qps"] > 0, "process fields")
            wall = rec["process_wall_ns"]
            for ranks in (rec["startup_ns"], wall, rec["rss_B"]):
                need(0 < ranks["p50"] <= ranks["p95"] == ranks["p99"], "eight process ranks")
            need(all(rec["startup_ns"][p] <= wall[p] for p in ("p50", "p99")), "readiness")
            total = 16 * SIZES[label.split("/")[0]] * 1e9 / rec["lifecycle_qps"]
            # Fourth and eighth order statistics bound the sum of eight positive clocks.
            need(4 * wall["p50"] + wall["p99"] <= total <= 4 * (wall["p50"] + wall["p99"]),
                 "lifecycle rate incompatible with wall times")
    return cells, launches
