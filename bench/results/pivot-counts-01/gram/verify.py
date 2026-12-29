"""Check the released observations, accounting and generated tables offline."""
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import report

MEMORY = 12 << 30
LIMIT = 1600 << 20
CUTS = (0, 16, 64)
ORDER = [[0, 16, 64], [16, 64, 0], [64, 0, 16], [64, 16, 0], [16, 0, 64], [0, 64, 16]]
RELEASE = {"README.md", "FIELDS.md", "RESULTS.md", "aggregates.json", "report.py",
           "verify.py", "test_verify.py"}


def need(test, message):
    if not test:
        raise ValueError(message)


def fields(obj, names):
    need(type(obj) is dict and set(obj) == set(names.split()), "wrong fields")


def vector(data, n):
    need(type(data) is list and len(data) == n and all(type(i) is int for i in data),
         "invalid vector")


def integer_tree(x):
    if type(x) is dict:
        for item in x.values():
            integer_tree(item)
    elif type(x) is list:
        for item in x:
            integer_tree(item)
    else:
        need(type(x) is int and 0 <= x < 1 << 63, "expected a nonnegative integer")


def parse(data):
    def unique(entries):
        out = dict(entries)
        need(len(out) == len(entries), "duplicate JSON key")
        return out
    return json.loads(data, object_pairs_hook=unique)


def check_coverage(c):
    fields(c, """requests eligible occurrences pairs whole cap historical_lengths zeros
                 over repeated missing_pairs moments_panel moments_whole gram_batches""")
    need((c["requests"], c["eligible"], c["occurrences"], c["pairs"], c["whole"]) ==
         (2658, 356, 769, 308, 32), "census")
    need(c["gram_batches"] == 36 and c["cap"] == 100000 and c["historical_lengths"] == 26,
         "check population")
    need(c["missing_pairs"] <= c["zeros"] <= c["pairs"] - c["over"] and
         c["repeated"] == 26, "zero or repeated counts")
    for name, scope, over in [("moments_panel", "pairs", c["over"]), ("moments_whole", "whole", 25)]:
        vector(c[name], 5)
        low, high, open_low, open_high, point = c[name]
        need(low + high + open_low + open_high == c[scope] and high + open_high == over
             and point <= low + high, "coverage partition")
    need(all(a >= b for a, b in zip(c["moments_panel"], c["moments_whole"], strict=True)),
         "whole cases must be a subset")
    need(c["moments_panel"][:2] == [51, 53] and c["moments_whole"][:2] == [3, 10]
         and c["moments_panel"][4] == 30, "prior results")


def check_geometry(g, m):
    fields(g, """all_feature_square cross_mass diagonal_bytes diagonal_products diagonal_slots
                 diagonal_sum disjoint_pairs forced_pairs incoming_square outgoing_square
                 pair_count_bounds peak pivots predicates sparse_entries strict_products triples""")
    n, p, w = g["triples"], g["predicates"], g["diagonal_slots"]
    need(n == 1253567798 and p == 8604 and w == 2*p and
         g["pivots"] == 364795285 and g["peak"] == 716, "snapshot dimensions")
    need(g["pivots"] <= g["diagonal_products"] <= 2*n <= g["diagonal_sum"] and
         (g["diagonal_sum"] - 2*n) % 2 == 0 and w <= g["diagonal_bytes"] <= 19*w,
         "diagonal arithmetic")
    need(g["all_feature_square"] == g["outgoing_square"] + g["incoming_square"] +
         2*g["cross_mass"] and g["cross_mass"]**2 <= g["outgoing_square"]*g["incoming_square"],
         "directional projections")
    vector(g["pair_count_bounds"], 2)
    low, high = g["pair_count_bounds"]
    need(low <= g["strict_products"] <= high and
         g["disjoint_pairs"] + g["forced_pairs"] <= w*(w-1)//2, "moment constraints")
    fields(m, "file_bytes matrix_bytes max_events peak trace_ns outer_ns")
    need(m["file_bytes"] == 53 + 16*p + 8*192 + 4 + 24*g["sparse_entries"] + 32
         and m["matrix_bytes"] == 48*192*(w+2), "six-flag accounting")
    vector(m["trace_ns"], 2)
    vector(m["outer_ns"], 2)
    need(all(0 < x <= y for x, y in zip(m["trace_ns"], m["outer_ns"], strict=True))
         and m["peak"] == MEMORY and m["max_events"] == 917, "historical protocol")


def pairs(k):
    return k*(k-1)//2


def check_band(count, touches, products, low, high):
    """Bound the sum of choose(width, 2) using the width limits of one band."""
    need(count > 0 and count*low <= touches <= count*high, "pivot band")
    mean, remainder = divmod(touches, count)
    minimum = count*pairs(mean) + remainder*mean
    wide, extra = divmod(touches-count*low, high-low)
    maximum = wide*pairs(high) + (count-wide)*pairs(low) + pairs(low+extra)-pairs(low)
    need(minimum <= products <= maximum, "strict work outside width bounds")


def check_arm(a, g, c):
    fields(a, """core_bytes cutoff decoded_postings deferred_features deferred_pairs
                 deferred_pivots explicit_pairs file_bytes matched_rows matrix_bytes
                 matrix_nonzero panel_corrections posting_bytes requests strict_bytes
                 strict_mass tiles""")
    width = g["diagonal_slots"]
    n, t = a["deferred_pivots"], a["deferred_features"]
    nz, byte_count = a["matrix_nonzero"], a["posting_bytes"]
    need(a["requests"] == c["pairs"] and a["explicit_pairs"] + a["deferred_pairs"] ==
         g["strict_products"] and nz <= a["explicit_pairs"] <= a["strict_mass"],
         "work conservation")
    need(a["file_bytes"] == 62 + 16*g["predicates"] + g["diagonal_bytes"] + width +
         byte_count + a["strict_bytes"] + 32 and
         2*nz + 1 <= a["strict_bytes"] <= 38*nz + 19, "wire lengths")
    tile_rows = (width+63)//64
    slots = tile_rows*(tile_rows+1)//2
    vector(a["tiles"], 5)
    used = sum(a["tiles"])
    body = sum((1 << i)*k*4096 for i, k in enumerate(a["tiles"]))
    need(used <= slots and used <= nz <= 4096*used and
         a["matrix_bytes"] == 24*slots + 16*tile_rows + body, "tile accounting")
    capacity = a["core_bytes"] - a["matrix_bytes"] - 104*width - 2*n
    min_jumps = max(0, (t - 255*width + 255)//256)
    need(t <= byte_count <= 20*t and capacity >= byte_count + 16*min_jumps and
         a["core_bytes"] <= LIMIT, "charged core")
    decoded, hits = a["decoded_postings"], a["matched_rows"]
    need(a["panel_corrections"] <= min(c["pairs"]-c["repeated"], hits)
         and 2*hits <= decoded <= 2*n*c["pairs"], "posting counters")
    if a["cutoff"] == 0:
        need(n == t == byte_count == a["deferred_pairs"] == capacity == 0,
             "unexpected eager postings")
        need(g["diagonal_sum"] + 2*a["strict_mass"] == g["all_feature_square"] and
             g["forced_pairs"] <= nz <= pairs(width)-g["disjoint_pairs"], "full triangle")
    else:
        need(n and decoded and hits and a["panel_corrections"], "missing hybrid work")


def check_arms(arms, g, c):
    need([a["cutoff"] for a in arms] == list(CUTS), "arm order")
    for a in arms:
        check_arm(a, g, c)
    e, h, t = arms
    need(e["file_bytes"] < t["file_bytes"] < h["file_bytes"] and
         t["core_bytes"] < e["core_bytes"] < h["core_bytes"], "observed cost ordering")
    for field in ("deferred_pivots", "deferred_features", "deferred_pairs", "panel_corrections"):
        need(e[field] <= t[field] <= h[field], "deferred nesting")
    for field in ("strict_mass", "matrix_nonzero", "explicit_pairs"):
        need(e[field] >= t[field] >= h[field], "explicit nesting")
    check_band(g["pivots"]-h["deferred_pivots"], g["diagonal_products"]-h["deferred_features"],
               h["explicit_pairs"], 1, 16)
    check_band(h["deferred_pivots"]-t["deferred_pivots"],
               h["deferred_features"]-t["deferred_features"],
               h["deferred_pairs"]-t["deferred_pairs"], 17, 64)
    check_band(t["deferred_pivots"], t["deferred_features"], t["deferred_pairs"], 65, g["peak"])


def check_phase(d, phase, arm):
    fields(d, """blocks events group_us outer_ns output pages peaks rss_kib sample
                 stages_ns system_us total_ns user_us""")
    build = phase == "build"
    for name, n in [("blocks", 2), ("sample", 4), ("peaks", 2), ("pages", 2),
                    ("output", 4), ("events", 6), ("stages_ns", 5 if build else 4)]:
        vector(d[name], n)
    need(min(d["stages_ns"]) > 0 and sum(d["stages_ns"]) == d["total_ns"] <=
         d["outer_ns"] < 900*10**9, "stage clocks")
    need(0 < d["user_us"] + d["system_us"] <= d["group_us"] and
         0 < d["rss_kib"]*1024 <= d["peaks"][1], "process observations")
    n, high, gap, near = d["sample"]
    before, after = d["peaks"]
    need(0 < before <= after < MEMORY and 0 < high <= after and not any(d["events"]),
         "cgroup observations")
    need(0 < n and 0 < gap <= d["outer_ns"] <= gap*(n+1) and near <= n and
         (near > 0) == (100*high >= 99*MEMORY), "sample envelope")
    size = arm["file_bytes"]
    need(d["pages"] == ([206208, (size+4095)//4096] if phase == "reopen" else [0, 0]),
         "residency")
    need((d["blocks"][0] == 0) == (phase == "reopen") and d["blocks"][1] > 0,
         "process block counters")
    if build:
        staging, logical, allocated, final = d["output"]
        need(0 < staging <= logical == size <= final <= allocated and
             allocated % 512 == final % 512 == 0 and near > 0, "output space")
    else:
        need(not any(d["output"]) and not near, "query observations")


def validate(data):
    integer_tree(data)
    fields(data, "format coverage geometry moments schedule arms trials")
    need(data["format"] == 1 and data["schedule"] == ORDER, "fixed design")
    check_coverage(data["coverage"])
    check_geometry(data["geometry"], data["moments"])
    check_arms(data["arms"], data["geometry"], data["coverage"])
    need(len(data["trials"]) == 18, "missing assignment")
    for i, row in enumerate(data["trials"]):
        fields(row, "block cutoff build cold reopen")
        arm = data["arms"][i % 3]
        need(row["block"] == i//3 and row["cutoff"] == arm["cutoff"], "unpaired trial")
        for phase in ("build", "cold", "reopen"):
            check_phase(row[phase], phase, arm)
        need(row["cold"]["peaks"][1] == row["reopen"]["peaks"][0], "cgroup continuity")
    for i in range(0, 18, 3):
        e, h, t = data["trials"][i:i+3]
        need(h["build"]["total_ns"] < t["build"]["total_ns"] < e["build"]["total_ns"],
             "claimed build ordering")
        for phase in ("cold", "reopen"):
            need(e[phase]["total_ns"] < t[phase]["total_ns"] < h[phase]["total_ns"],
                 "claimed batch ordering")


def verify_manifest():
    seen = set()
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        pin, name = line.split("  ", 1)
        need(name in RELEASE and name not in seen and re.fullmatch("[a-f0-9]{64}", pin),
             "malformed manifest")
        path = ROOT / name
        need(path.is_file() and not path.is_symlink() and sha256(path.read_bytes()).hexdigest() == pin,
             "release checksum mismatch")
        seen.add(name)
    need(seen == RELEASE, "incomplete release manifest")


def main():
    verify_manifest()
    data = parse((ROOT / "aggregates.json").read_bytes())
    validate(data)
    need((ROOT / "RESULTS.md").read_bytes() == report.render(data).encode(), "stale tables")
    print("Verified release checksums, 18 matched assignments, 54 processes and table bytes.")


if __name__ == "__main__":
    main()
