"""Integer byte and page accounting from an ordered, metadata-only frame ledger."""

from collections import Counter
import csv
from dataclasses import dataclass

STRIDE = 14
PAGE_SIZES = (4096, 16384)
STEP_CONTROLS = (14, 15, 18, 20, 21, 22, 23, 24)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def up(n, k):
    return (n + k - 1) // k


def packed(bits):
    return 8 * up(bits, 64)


def lane_bytes(n, marks, pivots):
    """All arrays independently padded, including the unmarked header-only case."""
    if n <= STRIDE:
        return Counter()
    cost = Counter(headers=16)
    if not marks:
        return cost
    cost["landmark_lows"] = packed(4 * marks)
    cost["landmark_highs"] = packed(marks + up(n, 16))
    cost["landmark_prefix"] = packed(16 * (up(n, 512) - 1))
    cost["previous"] = packed(marks * (marks - 1).bit_length())
    if pivots:
        words = up(up(n, 15) * 4, 64)
        cost["pivot_nibbles"] = 8 * words
        while words > 1:
            words = up(words, 64)
            cost["successor"] += 8 * words
    return cost


def separate_marks(n, step):
    cycles, extra = divmod(n, step + 1)
    return 2 * cycles + int(cycles > 0 and extra == step)


@dataclass(frozen=True)
class Lane:
    length: int
    width: int
    offset: int

    def checks(self):
        return up(self.length, up(self.length, 32)) + 2

    def max_side(self):
        return sum(lane_bytes(self.length, up(self.length, STRIDE), True).values())


def reconstruct(pack, storage):
    lines = csv.DictReader(pack.decode("ascii").splitlines(), delimiter="\t")
    require(
        lines.fieldnames
        == ("i p n mode b R hist_bits hist_bytes walk samples main tail actual charged".split()),
        "pack heading",
    )
    lanes = []
    modes = {k: Counter() for k in "FHI"}
    previous = start = 0
    for i, row in enumerate(lines):
        mode = row["mode"]
        require(mode in modes and int(row["i"]) == i, "frame identity")
        n, p, b, size = (int(row[k]) for k in ("n", "p", "b", "actual"))
        require(previous < p and size > 192 and size % 8 == 0, "frame bounds")
        require(9 <= b <= 19 and 1 <= n <= 300_000_000 and up(n, 1 << b) <= 1024, "block bounds")
        modes[mode].update(frames=1, triples=n, bytes=size)
        if mode == "I":
            cursor = start + size - int(row["main"])
            require(int(row["main"]) == packed(n * b) and int(row["tail"]) == 0, "I fields")
            require(cursor >= start + 192, "I offset")
            for index in range(0, n, 1 << b):
                u = min(1 << b, n - index)
                lanes.append(Lane(u, b, cursor))
                cursor += packed(u * b)
            require(cursor == start + size, "lane padding")
        start += size
        previous = p

    frames = sum(row["frames"] for row in modes.values())
    triples = sum(row["triples"] for row in modes.values())
    require(modes == storage["modes"], "mode totals")
    require((frames, triples) == (storage["frames"], storage["triples"]), "base roster")
    require(start + 32 * (frames + 1) == storage["bytes"], "base image extent")
    require(sum(lane.length for lane in lanes) == modes["I"]["triples"], "I coverage")
    return lanes


def schedule(lanes):
    freq = Counter((lane.width, lane.length) for lane in lanes)
    lines = ["width\tlength\tlanes"]
    for (bits, n), count in sorted(freq.items()):
        lines.append(f"{bits}\t{n}\t{count}")
    return ("\n".join(lines) + "\n").encode("ascii")


def controls(lanes, storage):
    """Recompute the fixed-stride and unlinked worst-case byte controls."""
    frames = storage["frames"]
    directory = 128 + 8 * (frames + 1) + packed(32 * (len(lanes) + 1))
    components = Counter(directory=directory)
    separate = {str(k): directory for k in STEP_CONTROLS}
    lengths = Counter(lane.length for lane in lanes)
    for n, count in lengths.items():
        for key, value in lane_bytes(n, up(n, STRIDE), True).items():
            components[key] += value * count
        for step in STEP_CONTROLS:
            m = separate_marks(n, step)
            require(m <= 65535, "pointer count")
            separate[str(step)] += count * sum(lane_bytes(n, m, False).values())
    cap = storage["triples"] * 4 - storage["bytes"]
    upper = sum(components.values())
    require(upper <= cap, "four-byte envelope")
    return dict(
        lanes=len(lanes),
        slots=sum(lane.length for lane in lanes),
        components=components,
        available=cap,
        woven_upper=upper,
        independent_cycle_upper=separate,
        free_after=cap - upper,
        rows=storage["triples"],
        measured=storage["bytes"],
        numeric_upper=upper + storage["bytes"],
        geometry_max=max(lengths),
    )


@dataclass(frozen=True)
class Footprint:
    scan: int
    lane_pages: int
    straddles: int


def prefix(lane, page):
    """Count the fields whose last bit is on each page. Every position ends one scan."""
    page_bits = 8 * page
    bias = 8 * (lane.offset % page)
    pages = up(bias + lane.length * lane.width, page_bits)
    finished = total = split = 0
    for pos in range(1, pages):
        last, remainder = divmod(pos * page_bits - bias, lane.width)
        total += pos * (last - finished)
        split += int(remainder != 0)
        finished = last
    total += pages * (lane.length - finished)
    return Footprint(total, pages, split)


def guarantee(lane, page, footprint, metadata):
    """Uniform census bound without using measured point or page totals."""
    n = lane.length
    d = min(n, STRIDE)
    S, U = footprint.straddles, footprint.lane_pages

    # A straddling field can affect at most d queries in its own segment.
    # Every other query visits at most d residual pages.
    def beyond(residual):
        threshold = 8 * (page * (metadata + residual) - lane.offset % page)
        return max(0, n - threshold // lane.width)

    strict = max(beyond(min(U, 2 * d)), beyond(min(U, d)) - d * S)
    cost = min(n * U, d * (n + S)) + n * metadata
    return strict, cost


def page_model(lanes, page):
    """Compare prefix costs with both full-lane and initial-prefix bounds."""
    full = Counter()
    census = {k: Counter() for k in ("residual", "lane", "lane_plus_two")}
    all_sizes = Counter()
    prefix_total = 0
    for lane in lanes:
        n, b = lane.length, lane.width
        foot = prefix(lane, page)
        prefix_total += foot.scan
        side = lane.max_side()
        side_max = up(side + page - 8, page) if side else 0
        for name, overhead in (
            ("residual", 0),
            ("lane", side_max),
            ("lane_plus_two", side_max + 2),
        ):
            minimum, bound = guarantee(lane, page, foot, overhead)
            use = foot.scan > bound
            totals = census[name]
            totals.update(
                lower_strict=minimum,
                chosen_lanes=int(use),
                chosen_slots=n * int(use),
                upper_all=bound,
                upper_choice=min(foot.scan, bound),
            )
        # Reproduce the source kit's older, alignment-free full-lane comparison.
        span = packed(n * b)
        lo = up(span, page)
        hi = up(span + page - 8, page)
        residual = min(hi, min(n, STRIDE) * (1 if 64 % b == 0 else 2))
        point = residual + side_max + 2
        full["slots_in_lanes_beating_full_scan_cold"] += n * int(point < lo)
        full["slots_in_lanes_beating_full_scan_cached"] += n * int(residual < lo)
        full["point_pages_upper"] = max(full["point_pages_upper"], point)
        full["whole_lane_pages_upper"] = max(full["whole_lane_pages_upper"], hi)
        full["fallback_pages_upper"] = max(full["fallback_pages_upper"], min(hi, point))
        all_sizes["possible_loss"] += n * int(
            min(n * foot.lane_pages, min(n, STRIDE) * (n + foot.straddles)) > foot.scan
        )
        all_sizes["nonempty"] += n * int(side != 0)
        all_sizes["max_meta"] += n * side_max
        all_sizes["split"] += foot.straddles
        all_sizes["max_residual"] += min(n * foot.lane_pages, min(n, STRIDE) * (n + foot.straddles))

    return dict(prefix=prefix_total, full=full, census=census, sizes=all_sizes)


def histogram_policy(selected, threshold, strides):
    """Bound collective excess even if no lane-to-stride assignment is available."""
    weighted = sum(int(size) * max(0, int(step) - threshold) for step, size in strides.items())
    if not selected:
        return weighted, 0
    shortest, longest = min(selected), max(selected)
    # A stride owning h targets can have at most floor(h / shortest)
    # selected lanes. Charge their full lengths, truncated at h.
    cap = sum(
        min(size, size // shortest * longest) * max(0, int(step) - threshold)
        for step, size in strides.items()
    )
    return weighted, cap


def selector(lanes, page, strides, threshold):
    """Choose whole lanes by initial-prefix work under a nominal stride."""
    selected = []
    base = gain = 0
    for lane in lanes:
        cost = prefix(lane, page)
        side = lane.max_side()
        extra = 2 + (up(side + page - 8, page) if side else 0)
        n = lane.length
        residual = min(n * cost.lane_pages, n * threshold + min(STRIDE, n) * cost.straddles)
        nominal = residual + extra * n
        base += cost.scan
        if nominal < cost.scan:
            gain += cost.scan - nominal
            selected.append(n)
    universal, penalty = histogram_policy(selected, threshold, strides)
    return dict(
        page_B=page,
        nominal=threshold,
        chosen_lanes=len(selected),
        chosen_slots=sum(selected),
        min_selected=min(selected, default=0),
        max_selected=max(selected, default=0),
        scan=base,
        nominal_saved=gain,
        global_penalty=universal,
        capped_penalty=penalty,
        saved_floor=gain - penalty,
        percent_floor=f"{100 * (gain - penalty) / base:.6f}",
    )
