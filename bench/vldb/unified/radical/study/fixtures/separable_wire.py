"""Independent verification of the page grammar, using canonical input alone."""
from collections import Counter
from functools import lru_cache
from itertools import permutations
from operator import itemgetter
import struct


AXES = range(3)
PRIORITIES = tuple(itemgetter(*p) for p in permutations(AXES))
ROLES = ("s", "p", "o")
MODES = ("points", "pairs", "greedy")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def shuffled():
    """Distinct IDs, two independent role interleavings, fixed shuffle algorithm."""
    mask = (1 << 64) - 1
    state = 0xA36B_4901_57FC_D892
    count = 8193

    def mix():
        nonlocal state
        state = (state + 0x9E3779B97F4A7C15) & mask
        z = state
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9 & mask
        z = (z ^ (z >> 27)) * 0x94D049BB133111EB & mask
        return z ^ (z >> 31)

    def shuffled_ids(salt):
        order = [(i * 0xE6546B64_0B9EC525 + salt) & mask for i in range(count)]
        for i in range(count - 1, 0, -1):
            j = mix() % (i + 1)
            order[i], order[j] = order[j], order[i]
        return order

    pairs = zip(shuffled_ids(3), shuffled_ids(7))
    return b"".join(struct.pack("<QQQ", i * 0x0007_FFFF_FFFF_FFFF, p, o)
                    for i, (p, o) in enumerate(pairs))


def cuts(rows, spans):
    """Test maximality by all recursive splits and the six full orders."""
    for lo, hi in spans[:-1]:
        ranks = tuple(tuple(key(x) for x in rows[lo:hi+1]) for key in PRIORITIES)

        @lru_cache(None)
        def legal_suffix(i):
            # All factors omitting the last row are legal by heredity.
            if i == hi-lo:
                return True
            for mid in range(i + 1, hi-lo + 1):
                if all(max(v[i:mid]) < min(v[mid:]) or min(v[i:mid]) > max(v[mid:])
                       for v in ranks) and legal_suffix(mid):
                    return True
            return False

        require(not legal_suffix(0), "greedy cut can be extended")


def expected_ids(rows, spans, fields, data, pos, forest):
    """Recreate the three run streams from independent per-role sorts."""
    counts = {}
    sums = 0
    for i, name in enumerate(ROLES):
        values = [x[i] for x in rows]
        origin = min(values)
        width = (max(values) - origin).bit_length()
        starts = word = n = 0
        for lo, hi in spans:
            previous = None
            for j, x in enumerate(sorted(values[lo:hi]), lo):
                if previous != x:
                    starts |= 1 << j
                    word |= (x - origin) << (width * n)
                    previous = x
                    n += 1
        require(fields[i] & 127 == width, "width")
        expected = origin, starts
        require(struct.unpack_from("<QQ", data, pos + i*16) == expected, "minimum or runs")
        bytes_used = (width * n + 7) // 8
        counts[name] = bytes_used
        arm = pos + 48 + sums
        require(data[arm:arm+bytes_used] == word.to_bytes(bytes_used, "little"), "delta bytes")
        sums += bytes_used
        forest[name + "_runs"] += n
    return counts


def labels(controls, rows, spans, totals):
    """Validate nontrivial branches by checking split extrema in source coordinates."""
    def tree(a, b, slot):
        if b == a + 1:
            return 0
        code = controls[slot]
        if code == 0:
            require(not any(controls[slot:slot+b-a-1]), "hidden command")
            require(all(x <= y for i in range(a+1, b)
                        for x, y in zip(rows[i-1], rows[i])), "hidden inversion")
            return 0

        mid = a + (code & 63)
        require(a < mid < b, "left span")
        sign = code >> 6
        constant = []
        for k in AXES:
            left = [r[k] for r in rows[a:mid]]
            right = [r[k] for r in rows[mid:b]]
            same = min(left) == max(left) == min(right) == max(right)
            constant.append(same)
            backwards = k > 0 and bool(sign & k)
            if backwards:
                require(min(left) > max(right), "overlapping backwards split")
                totals[ROLES[k] + "_reversed"] += 1
            elif sign:
                require(same or max(left) < min(right), "mixed tie")
            else:
                require(max(left) <= min(right), "overlapping forwards split")
        totals["sop_extra"] += int(constant[0] and sign & 2 != 0)
        totals["pos_extra"] += int(constant[1] and sign & 2 != 0)
        totals["ops_extra"] += int(constant[2] and sign & 1 != 0)
        child = tree(a, mid, slot+1) | tree(mid, b, slot+mid-a)
        live = child | sign
        require(live != 0, "redundant explicit branch")
        totals["live"] += 1
        totals["p_live"] += int(live & 1 != 0)
        totals["o_live"] += int(live & 2 != 0)
        totals["together"] += int(live == 3)
        return live

    for i, (a, b) in enumerate(spans):
        tree(a, b, a-i)


def page(data, rows, rule, validate_cut, forest, counts, shape, sizes):
    n = len(rows)
    fields = data[:3]
    compact, monotone, single = tuple((v >> 7) for v in fields)
    roots = 1 if single else struct.unpack_from("<Q", data, 3)[0]
    require(roots & 1 and roots < 1 << n and single == (roots == 1), "roots")
    points = [i for i in range(n) if roots >> i & 1]
    spans = list(zip(points, points[1:] + [n]))
    if rule == "greedy":
        if validate_cut:
            cuts(rows, spans)
    else:
        limit = 1 if rule == "points" else 2
        require(points == list(range(0, n, limit)), "forced cap")
    shape.update(b-a for a, b in spans)
    pos = 3 + 8*(1-single)
    role_bytes = expected_ids(rows, spans, fields, data, pos, forest)
    payload = 24 + sum(role_bytes.values())
    pos += payload + 24
    slots = n - len(spans)
    if compact:
        mask = struct.unpack_from("<Q", data, pos)[0]
        pos += 8
        require(mask < 1 << slots, "sparse command mask")
    else:
        mask = 0 if monotone else (1 << slots) - 1
    require(pos + mask.bit_count() == len(data), "slot length")
    raw = iter(data[pos:])
    commands = [next(raw) if mask >> j & 1 else 0 for j in range(slots)]
    live = sum(c != 0 for c in commands)
    require(monotone == (live == 0) and compact == (0 < live < slots-8), "page flags")
    require(not compact or len(data) - pos == live, "sparse filler")
    labels(commands, rows, spans, counts)
    forest.update(dict(rows=n, pages=1, packets=len(points), single=single,
                       monotone=monotone, compact=compact, explicit=live))
    counts.update(dict(internal=slots, stored=mask.bit_count(), occupancy=8*compact,
                       root_bytes=8*(1-single), **role_bytes))
    sizes.update(dict(payload=payload, framing=3, navigation=len(data)-3-payload))


def verify(image, source, rule):
    require(rule in MODES, "unknown policy")
    require(image[-8:] == b"TLSG0001", "tag")
    n = struct.unpack_from("<Q", image, len(image)-16)[0]
    require(n*24 == source.stat().st_size, "row count")
    pages = (n + 63)//64
    top = len(image) - 16 - 8*(pages+1)
    directory = struct.unpack_from(f"<{pages+1}Q", image, top)
    require(directory[0] == 0 and directory[-1] == top, "directory")
    shape, forest, counts = Counter(), Counter(), Counter()
    sizes = Counter(payload=0, navigation=8*(pages+1), framing=16, replicas=0)
    last = None
    sampled = 0
    with source.open("rb") as stream:
        for i, (lo, hi) in enumerate(zip(directory, directory[1:])):
            rows = list(struct.iter_unpack("<QQQ", stream.read(64*24)))
            require(lo < hi and len(rows) == min(64, n-64*i), "page boundaries")
            require(all(x < y for x, y in zip(rows, rows[1:])), "local SPO")
            require(last is None or last < rows[0], "global SPO")
            last = rows[-1]
            sample = i % 97 == 0 or i == pages-1
            sampled += int(rule == "greedy" and sample)
            page(image[lo:hi], rows, rule, sample, forest, counts, shape, sizes)
    require(counts["live"] == forest["explicit"], "active command accounting")
    require(counts["p_live"]+counts["o_live"]-counts["together"] == counts["live"],
            "overlapping labels")
    require(sum(sizes.values()) == len(image), "image budget")
    counts["joint_collapsed"] = counts["internal"] - counts["live"]
    for k in ROLES:
        counts[k + "_collapsed"] = counts["internal"] - counts[k + "_live"]
    counts["sign_bits"] = 2*counts["stored"]
    counts["split_bits"] = 6*counts["stored"]
    for field in ("live", "p_reversed", "o_reversed", "together", "p_live", "o_live",
                  "sop_extra", "pos_extra", "ops_extra"):
        counts[field] += 0
    return dict(forest=forest, costs=counts, size=sizes, sampled=sampled,
                hist={str(k): v for k, v in sorted(shape.items())})
