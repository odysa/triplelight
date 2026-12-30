"""A closed, study-specific projection. Only counts, design labels and durations."""
import csv
import hashlib
import io
import itertools
import stat
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
APIS = ("ids", "owned", "http")
ARMS = ("VS", "VW", "SS", "SW")
LABEL = dict(zip(("suffix", "weighted", "inc_suffix", "inc_weighted"), ARMS, strict=True))
ROSTER = "1f2dc4cbdc3433ca7234a3d97f01f7a557ac95066a5b74ab4a6d6f0cbbaf0c08"
BASE = "slot block api arm case matches rows".split()
RES = "startup_ns worker_ns elapsed_ns rss_bytes scratch_peak ready_io_read_bytes last_io_read_bytes".split()
TIMED = BASE + "passes files resident prep_ns".split() + RES + [
    f"{f}{j}_ns" for f in ("api", "wall", "step") for j in range(1, 5)]
WORK = ("first skipped runs inner_ranges allocations rank_reads rank_ids weighted_outer weighted_groups "
        "weighted_windows weighted_slots weighted_scratch profile_complete profile_total profile_bytes "
        "profile_build_reads profile_points profile_hits merge_rows merge_runs merge_retired "
        "suffix_seeks suffix_fetched suffix_rows suffix_examined suffix_used suffix_weight").split()
DIAG = BASE + ["route"] + WORK


def check(ok, name):
    if not ok:
        raise ValueError(name)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path, pin=None, limit=2 << 20):
    s = path.lstat()
    check(stat.S_ISREG(s.st_mode) and s.st_size <= limit, "bounded regular input")
    data = path.read_bytes()
    check(pin is None or sha(data) == pin, "input digest")
    return data


def table(header, rows):
    out = io.StringIO(newline="")
    w = csv.writer(out, delimiter="\t", lineterminator="\n")
    w.writerow(header)
    for row in rows:
        check(len(row) == len(header), "width")
        w.writerow(row)
    return out.getvalue().encode("ascii")


def encode(fields, rows):
    return table(fields, [[r[k] for k in fields] for r in rows])


def decode(fields, blob):
    lines = csv.DictReader(io.StringIO(blob.decode("ascii")), delimiter="\t")
    check(lines.fieldnames == fields, "column names")
    result = []
    for row in lines:
        for k, v in row.items():
            if k not in ("route", "api", "arm"):
                check(v.isdigit() and len(v) <= 19, "integer field")
                row[k] = int(v)
        result.append(row)
    check(encode(fields, result) == blob, "canonical TSV")
    return result


def cases():
    text = read(HERE / "cases.csv", ROSTER).decode("ascii")
    entries = list(csv.DictReader(io.StringIO(text)))
    check(len(entries) == 13, "panel")
    for i, c in enumerate(entries):
        for k in ("case", "total", "offset", "rows", "orientation", "limit"):
            c[k] = int(c[k])
        gap = c["total"] - c["offset"]
        check(i == c["case"] and c["limit"] == 127 and c["rows"] == max(0, min(127, gap)), "page")
        check(c["orientation"] == int(c["id"] == "158"), "role")
    return entries


def schedule():
    def order(second):
        def key(p):
            i, mode = p
            prefix = "second/" if second else ""
            return sha(f"w2x2-v1/{i}/{prefix}{mode}".encode())
        return sorted(itertools.product(range(13), APIS), key=key)

    first, second = order(False), order(True)
    start = {}
    for n, mode in enumerate(APIS):
        for rank, pair in enumerate(p for p in first if p[1] == mode):
            start[pair] = rank + n
    for b, pairs in enumerate((first, first, first, second, second)):
        backward = b in (2, 4)
        for case, api in reversed(pairs) if backward else pairs:
            shift = start[case, api] + (-1 if b == 0 else int(b >= 3))
            for step in ((2, 3, 1, 0) if backward else (0, 1, 3, 2)):
                yield b, api, case, ARMS[(shift + step) % 4]


def check_timing(r):
    check(r["passes"] == 1 and r["files"] == 8 and r["resident"] == 0, "file-cache gate")
    check(0 < r["startup_ns"] <= 140_000_000_000 and r["prep_ns"] > 0, "startup")
    check(r["rss_bytes"] > 0 and r["scratch_peak"] == 0 and
          r["last_io_read_bytes"] >= r["ready_io_read_bytes"] > 0, "resource counters")
    total = r["startup_ns"]
    for j in range(1, 5):
        api, wall, step = (r[f"{field}{j}_ns"] for field in ("api", "wall", "step"))
        check(0 < api <= wall <= 34_000_000_000 and step >= wall, "clock nesting")
        total += step
    check(total <= r["worker_ns"] <= r["elapsed_ns"] - r["prep_ns"], "lifetime")


def check_route(r, c):
    check(r["first"] == c["orientation"] and r["skipped"] == min(c["total"], c["offset"]), "skip")
    if r["arm"].endswith("W"):
        interior = c["group"] == "interior"
        check(r["route"] == ("weighted_window" if interior else "weighted_no_window"), "provider dispatch")
        windows, slots, scratch = (r[f"weighted_{k}"] for k in ("windows", "slots", "scratch"))
        width = 32 if r["arm"] == "VW" else 16
        check(bool(windows) == bool(slots) == bool(scratch) == interior and slots >= windows and
              scratch % width == 0 and r["weighted_groups"] >= scratch // width, "weighted address work")
        check(not any(r[k] for k in ("runs", "inner_ranges", "rank_ids", "rank_reads", *WORK[12:])),
              "rectangle work on weighted")
    else:
        tail = c["group"] == "tail"
        check(not any(r[k] for k in WORK[7:12]) and r["route"] == ("suffix_used" if tail else "suffix_other"),
              "suffix policy")
        check(r["profile_complete"] == int(c["group"] != "head") and
              r["profile_total"] == r["profile_complete"] * c["total"], "profile total")
        check(r["suffix_used"] == int(tail) and bool(r["suffix_seeks"]) == tail and
              r["suffix_fetched"] == r["suffix_rows"] == r["suffix_examined"] and
              bool(r["suffix_rows"]) == tail, "suffix work")
        if tail:
            check(0 < c["total"] - c["offset"] <= min(4096, r["suffix_weight"]), "suffix depth")


def validate(diag, timed, roster):
    check((len(diag), len(timed)) == (156, 624), "denominators")
    for i, (row, key) in enumerate(zip(diag + timed, schedule(), strict=True)):
        b, api, case, arm = key
        check((row["slot"], row["block"], row["api"], row["case"], row["arm"]) == (i, *key), "schedule")
        check(row["matches"] == (4 if b else 1) and row["rows"] == roster[case]["rows"], "answer")
        if b:
            check_timing(row)
        else:
            check_route(row, roster[case])
    for api, case in itertools.product(APIS, range(13)):
        selected = {r["arm"]: r for r in diag if (r["api"], r["case"]) == (api, case)}
        v, s = selected["VW"], selected["SW"]
        check(all(v[k] == s[k] for k in ("weighted_outer", "weighted_windows", "weighted_slots")) and
              v["weighted_scratch"] == s["weighted_scratch"] * 2 and
              v["weighted_groups"] >= s["weighted_groups"], "provider witness")
        group = [r for r in timed if (r["api"], r["case"]) == (api, case)]
        positions = Counter((r["arm"], r["slot"] % 4) for r in group)
        check(positions == Counter(itertools.product(ARMS, range(4))), "position balance")
        adj = [(r["arm"], t["arm"]) for r, t in itertools.pairwise(group) if r["block"] == t["block"]]
        check(Counter(adj) == Counter(itertools.permutations(ARMS, 2)), "predecessor balance")
    check(sum(r["matches"] for r in diag + timed) == 2652, "reference denominator")
