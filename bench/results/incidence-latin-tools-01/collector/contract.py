"""Fixed roster, crossover schedule and route gate for one sealed two-by-two panel."""
import csv
from functools import lru_cache
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "7d89aea83f42d356723ab1ae532416189e0db025016902d29e23b12761f0e096"
CASES = "1f2dc4cbdc3433ca7234a3d97f01f7a557ac95066a5b74ab4a6d6f0cbbaf0c08"
PAGES = "52c1315bac2e1d923e3838b2a53eba557ae19ce1f1739b8633b0875d2de5ac00"
STOCK = "7f6a8e2306d05afa2edfd293482c50418eaccfa368f9e011ba8e36da5839ab89"
SEG = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
DICTIONARY = "6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b"
ARMS = ("suffix", "weighted", "inc_suffix", "inc_weighted")
APIS = ("ids", "owned", "http")
LIMITS = dict(cache_mb=1024, memory_mb=1024, timeout=30, grace=4, startup_timeout=140,
              threads=1, scratch_mb=256, file_mb=64, min_free_mb=4096)
SWITCH_OFF = False
BLOCKS = {"probe": 0} if SWITCH_OFF else {"probe": 0, "mirror": 2, "latin": 4}
AS_LIMIT = 12 << 30
DEEP = (1, 6, 10, 11, 12)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def wire(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


@lru_cache(maxsize=1)
def cases():
    path = HERE / "cases.csv"
    require(sha(path) == CASES, "case seal")
    with path.open(encoding="ascii", newline="") as stream:
        rows = tuple(csv.DictReader(stream))
    require([int(r["case"]) for r in rows] == list(range(13)), "case order")
    require(tuple(i for i, r in enumerate(rows) if r["group"] == "interior") == DEEP, "deep set")
    return rows


def key(item):
    return hashlib.sha256(f"w2x2-v1/{item[0]}/{item[1]}".encode()).digest()


def batch(design):
    # Each within-API rank gives a Williams rotation. Distribute the spare
    # rotations from the three sets of thirteen cases across start positions.
    pairs = sorted(((i, api) for api in APIS for i in range(len(cases()))), key=key)
    shifts = {}
    for extra, api in enumerate(APIS):
        for k, pair in enumerate(p for p in pairs if p[1] == api):
            shifts[pair] = k + extra
    slots = []
    for b in range(BLOCKS[design] + 1):
        # 3 and 4 fill each remaining position, with a different case order.
        jobs = pairs if b < 3 else sorted(pairs, key=lambda p: key((p[0], "second/" + p[1])))
        backward = b in (2, 4)
        for c, api in (reversed(jobs) if backward else jobs):
            turn = shifts[c, api] + (3 if b == 0 else int(b >= 3))
            arms = [ARMS[(turn + m) % 4] for m in (0, 1, 3, 2)]
            for arm in (reversed(arms) if backward else arms):
                slots.append(dict(case=c, api=api, arm=arm, block=b, warmup=0,
                                  calls=4 if b else 1, phase="timed" if b else "diag",
                                  cache="cold" if b else "natural"))
    return dict(cases=[dict(id=r["id"], limit=int(r["limit"]), offset=int(r["offset"]))
                       for r in cases()], slots=slots, limits=LIMITS)


def check_answer(job, row):
    # Bind two orientations in the private oracle and one physical order
    # on this panel, including empty results and symmetric aliases.
    c = cases()[job["case"]]
    row["reference_match"] = (job["sent"] == c["request_sha256"] and
                              row.get("order") == c["order_sha256"] and
                              row.get("bag") == c["bag_sha256"] and
                              int(c["orientation"]) in row.get("roles", []))
    require(row["reference_match"], "fixed answer or request drift")


def check_route(job, row):
    if job["phase"] != "diag":
        return
    c = cases()[job["case"]]
    t = row["trace"]
    require(row["factor"]["scope"] in ("verbatim", "excerpt"), "unregistered plan vocabulary")
    require(t["page_first"] == int(c["orientation"]), "orientation")
    if job["arm"].endswith("suffix"):
        row["route"] = "suffix_used" if t["page_suffix_used"] else "suffix_other"
        return
    state = t["page_weighted"]
    if state != "used":
        row["route"] = "fallback_" + state
        raise ValueError("weighted provider refused")
    windows = t["page_weighted_windows"]
    row["route"] = "weighted_window" if windows else "weighted_no_window"
    if job["case"] in DEEP:
        require(windows > 0 and t["page_weighted_groups"] > 0 and
                t["page_weighted_slots"] >= windows and t["page_weighted_scratch"] > 0,
                "missing address work on a deep page")
