"""Validate the fixed seven-arm design and release without any measurement dependencies."""

from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from extract import PINS, need, sha, verify

HERE = Path(__file__).resolve().parent
DATA = HERE / "evidence"
ARCHIVE = DATA / "archive"
TOTAL = {"155": 3798059560441, "158": 368869491}
ARMS = ("stock", "off", "on", "rank", "adaptive", "profile", "suffix")
APIS = ("ids", "owned", "http")
LIMITS = dict(
    cache_mb=1024,
    memory_mb=1024,
    timeout=30,
    grace=4,
    startup_timeout=140,
    threads=1,
    scratch_mb=256,
    file_mb=64,
    min_free_mb=4096,
)
FIELDS = (
    "elapsed_ns",
    "worker_ns",
    "startup_ns",
    "call_span_ns",
    "rss_bytes",
    "user_us",
    "system_us",
    "input_blocks",
    "output_blocks",
    "major_faults",
    "minor_faults",
    "scratch_peak",
    "samples",
)
WORK = (
    "page_first",
    "page_runs",
    "page_skipped",
    "page_inner_ranges",
    "page_allocations",
    "page_rank_reads",
    "page_rank_ids",
    "page_merge_runs",
    "page_merge_rows",
    "page_merge_retired",
    "page_profile_bytes",
    "page_profile_hits",
    "page_profile_points",
    "page_profile_build_reads",
    "page_profile_complete",
    "page_profile_total",
    "page_suffix_seeks",
    "page_suffix_rows",
    "page_suffix_used",
    "page_suffix_weight",
)


def wire(obj):
    return (json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()


def save(path, obj):
    with path.open("xb") as f:
        f.write(wire(obj))


def digest(obj):
    return sha256(wire(obj)).hexdigest()


def load():
    verify(ARCHIVE / "SHA256SUMS", "public")
    with gzip.open(ARCHIVE / "observations.json.gz", "rb") as f:
        raw = f.read(2 << 20)
    packet = json.loads(raw)
    need(wire(packet) == raw, "noncanonical ledger")
    fixed = {
        "inventory.json": "7f6a8e2306d05afa2edfd293482c50418eaccfa368f9e011ba8e36da5839ab89",
        "origin.json": "2b53cf4442022fb5909ed22a34f17adf5d578ab1f3e4b6587dc51d949842af5f",
        "cache.csv": "449dfaa868a0b937794fd1e250bb6f85195db7657cdc75f80e7fa00c616fd5e3",
    }
    for name, key in fixed.items():
        need(sha(DATA / name) == key, "metadata seal")
    with (DATA / "cache.csv").open(encoding="ascii", newline="") as f:
        hooks = list(csv.DictReader(f))
    return (
        packet,
        json.loads((DATA / "origin.json").read_bytes()),
        json.loads((DATA / "inventory.json").read_bytes()),
        hooks,
    )


def schedule(packet, origin):
    """Reconstruct the entire fixed assignment, including reverse order and diagnostic links."""
    cases = [{k: c[k] for k in ("id", "limit", "offset")} for c in packet["cases"]]
    pairs = [(case, api) for case in range(13) for api in APIS]
    pairs.sort(key=lambda e: sha256(f"incidence1:{e[0]}:{e[1]}".encode()).digest())
    slots = []
    design = []
    links = {}
    pattern = [0, 1, 6, 2, 5, 3, 4]
    for block in range(3):
        jobs = list(enumerate(pairs))
        if block == 2:
            jobs.reverse()
        for i, (case, api) in jobs:
            arms = [ARMS[(i + p) % 7] for p in pattern]
            if block == 0:
                arms = arms[3:] + arms[:3]
            if block == 2:
                arms.reverse()
            for arm in arms:
                spec = dict(
                    case=case,
                    api=api,
                    arm=arm,
                    block=block,
                    calls=4 if block else 1,
                    warmup=0,
                    cache="cold" if block else "natural",
                    phase="timed" if block else "diag",
                )
                design.append(spec)
                slot = len(slots)
                if not block:
                    links[case, api, arm] = slot
                slots.append(
                    dict(
                        spec, slot=slot, diagnostic=links[case, api, arm], sent=origin["requests"][case]
                    )
                )
    need(digest(dict(cases=cases, slots=design, limits=LIMITS)) == PINS["roster"], "assignment hash")
    need(
        digest(slots) == "cd931982a64f9e4c34ffa684cfee9a0de1493780179c2193108dc50238c82136",
        "request order",
    )
    return slots


def metadata(packet, origin, inventory):
    need(
        set(packet) == {"format", "trusted", "limits", "receipts", "builds", "cases", "workers"}
        and packet["trusted"] is True
        and packet["format"] == "wdbench-derived-7-public-v1",
        "untrusted",
    )
    need(
        origin["anchors"] == PINS
        and digest(packet["receipts"])
        == "0aacce88785966c5558d8f4521c0aad4a639da4f8eeefb707779efcbafa518f7",
        "receipts",
    )
    need(
        digest(packet["builds"]) == "6222379046736fc09344e9d905266da9b9e9aaedacb05078699d92794c7bc423",
        "binaries",
    )
    need(
        inventory["triples"] == 1253567798 and digest(inventory) == packet["receipts"]["inventory_sha"],
        "snapshot",
    )
    limits = dict(LIMITS, expected_triples=1253567798, max_rows=128, max_bytes=65536)
    need(wire(packet["limits"]) == wire(limits), "resource policy")
    need(
        digest(packet["cases"]) == "e0fbe9f1b1cd6a87ca482726f5b86bfd312901416cb348a0f53fee454d631758",
        "reference",
    )
    rows = 0
    for case in packet["cases"]:
        n = min(127, max(0, TOTAL[case["id"]] - case["offset"]))
        need(
            case["limit"] == 127
            and len(case["orientations"]) == 2
            and all(x["rows"] == n for x in case["orientations"]),
            "page bounds",
        )
        rows += 2 * n
    need(rows == origin["reference_rows"] == 2354, "reference volume")


def integer(x):
    return type(x) is int and x >= 0


def process(item, job, hook, inventory):
    cold = job["phase"] == "timed"
    need(set(item) == {"job", "ok", "reason", "details", "exit", *FIELDS}, "worker fields")
    need(
        all(integer(item[k]) for k in FIELDS) and item["exit"] == (-15 if job["api"] == "http" else 0),
        "worker status",
    )
    need(
        item["samples"] > 0 and item["rss_bytes"] > 0 and item["scratch_peak"] == 0, "resource counters"
    )
    need(
        hook["slot"] == str(job["slot"])
        and hook["cap_bytes"] == str(12 << 30)
        and hook["passes"] == str(int(cold)),
        "preparation",
    )
    resident = {"resident_" + f: ("0" if cold else "") for f in inventory["bytes"]}
    need({k: v for k, v in hook.items() if k.startswith("resident_")} == resident, "cache observation")
    need(
        hook["hook_ns"].isdigit() and 0 < int(hook["hook_ns"]) <= item["elapsed_ns"] - item["worker_ns"],
        "hook clock",
    )
    details = item["details"]
    span = sum(c["exchange_ns"] + c["gap_ns"] for c in details) - details[0]["gap_ns"]
    need(
        span == item["call_span_ns"]
        and 0 < item["startup_ns"]
        and item["startup_ns"] + span + details[0]["gap_ns"] <= item["worker_ns"],
        "worker span",
    )


def trace(t, case, arm, c):
    mode = "scan" if arm == "on" else arm
    need(
        t["active"] is True
        and t["page_mode"] == mode
        and t["patterns"] == 2
        and t["in"] == 1
        and t["out"] == c["rows"]
        and t["page_first"] in c["roles"],
        "diagnostic activation",
    )
    total = TOTAL[case["id"]]
    need(t["page_skipped"] == min(case["offset"], total), "wrong offset")
    reads, ids = t["page_rank_reads"], t["page_rank_ids"]
    need(
        reads <= ids <= c["rows"] and bool(reads) == bool(ids) and (mode != "scan" or reads == 0),
        "rank reads",
    )
    keys = set(WORK[:7])
    if mode in ("adaptive", "profile", "suffix"):
        keys.update(WORK[7:10])
        need(not any(t[k] for k in WORK[7:10]), "unexpected merge activity")
    if mode in ("profile", "suffix"):
        keys.update(WORK[10:15])
        need(
            t["page_profile_bytes"] <= 1 << 20
            and t["page_profile_bytes"] % 8 == 0
            and t["page_profile_hits"] + t["page_profile_points"] <= t["page_runs"],
            "profile accounting",
        )
        complete = t["page_profile_complete"]
        need(complete in (0, 1) and bool(complete) == (case["offset"] > 0), "profile completeness")
        if complete:
            keys.add("page_profile_total")
            need(t.get("page_profile_total") == total, "certified total")
    if mode == "suffix":
        keys.update(WORK[16:19])
        gap = total - case["offset"]
        used = t["page_suffix_used"]
        need(used == int(1 <= gap <= 4096), "suffix eligibility")
        if used:
            keys.add("page_suffix_weight")
            need(
                complete
                and gap <= t.get("page_suffix_weight", 0) <= total
                and t["page_suffix_seeks"] > 0
                and t["page_suffix_rows"] > 0,
                "uncertified suffix",
            )
        else:
            need(t["page_suffix_rows"] == t["page_suffix_seeks"] == 0, "unobserved suffix work")
    need(
        set(t) == keys | {"active", "page_mode", "in", "out", "patterns", "us"}
        and all(integer(t[k]) for k in keys | {"in", "out", "patterns", "us"}),
        "counter schema",
    )


def verify_call(c, index, job, case, prior, valid):
    need(type(c["index"]) is int and c["index"] == index and c["warmup"] is False, "call order")
    need(
        c["valid"] is valid and c["status"] == c["reason"] == ("ok" if valid else "memory_limit"),
        "call outcome",
    )
    keys = {
        "index",
        "warmup",
        "valid",
        "status",
        "reason",
        "api_ns",
        "wall_ns",
        "exchange_ns",
        "gap_ns",
        "body",
        "bytes",
    }
    need(
        all(integer(c[k]) for k in ("api_ns", "wall_ns", "gap_ns", "exchange_ns", "bytes"))
        and 0 < c["api_ns"] <= c["wall_ns"] <= c["exchange_ns"]
        and c["wall_ns"] <= 34 * 10**9,
        "call clock",
    )
    need(re.fullmatch("[0-9a-f]{64}", c["body"]), "frame digest")
    if not valid:
        keys.add("trace")
        if job["api"] == "http":
            keys.add("http_status")
        need(
            c["trace"] == {"active": False}
            and c.get("http_status") == (503 if job["api"] == "http" else None)
            and c["bytes"] == (94 if job["api"] == "http" else 0),
            "refusal details",
        )
    else:
        keys.update(("columns", "order", "bag", "rows", "roles", "bag_roles"))
        need(
            c["columns"] == ["x1", "x2", "x3"]
            and c["rows"] == case["orientations"][0]["rows"]
            and 0 < c["bytes"] <= 65536,
            "answer shape",
        )
        for field, labels in (("order", "roles"), ("bag", "bag_roles")):
            expected = [i for i, ref in enumerate(case["orientations"]) if ref[field] == c[field]]
            need(expected and expected == c[labels], "answer commitment")
        if job["phase"] == "diag":
            keys.add("trace")
            trace(c["trace"], case, job["arm"], c)
        else:
            keys.update(("same_order", "same_bag"))
            need(
                prior["ok"]
                and c["same_order"] is True
                and c["same_bag"] is True
                and all(c[k] == prior["details"][0][k] for k in ("order", "bag", "columns")),
                "diagnostic drift",
            )
    need(set(c) == keys, "call schema")


def checked(packet, origin, inventory, hooks):
    metadata(packet, origin, inventory)
    slots = schedule(packet, origin)
    need(len(packet["workers"]) == len(slots) == 819 and len(hooks) == 663, "assignment coverage")
    prepare = iter(hooks)
    answers = {}
    work = {}
    results = []
    status = Counter()
    for j, item in zip(slots, packet["workers"], strict=True):
        need(wire(j) == wire(item["job"]) and len(item["details"]) == j["calls"], "different treatment")
        timed = j["phase"] == "timed"
        prior = results[j["diagnostic"]] if timed else None
        blocked = timed and not prior["ok"]
        success = j["arm"] not in ARMS[:2]
        need(
            item["ok"] is success
            and item["reason"] == ("ok" if success else "blocked" if blocked else "memory_limit"),
            "arm outcome",
        )
        record = dict(item, slot=j["slot"])
        if blocked:
            need(set(item) == {"job", "details", "ok", "reason"}, "blocked resources")
            record["blocked"] = "diagnostic"
        for index, c in enumerate(item["details"]):
            status[c["status"]] += 1
            if blocked:
                need(
                    wire(c)
                    == wire(
                        dict(
                            index=index, warmup=False, status="unissued", reason="unissued", valid=False
                        )
                    ),
                    "blocked call",
                )
                continue
            case = packet["cases"][j["case"]]
            verify_call(c, index, j, case, prior, success)
            if success:
                signature = tuple(c[k] for k in ("order", "bag", "body", "rows"))
                need(
                    answers.setdefault(j["case"], signature) == signature, "cross-arm or API difference"
                )
                if not timed:
                    identity = j["case"], j["arm"]
                    signature = {k: v for k, v in c["trace"].items() if k != "us"}
                    need(work.setdefault(identity, signature) == signature, "counter disagreement")
        if not blocked:
            process(item, j, next(prepare), inventory)
        results.append(record)
    need(
        next(prepare, None) is None
        and len(work) == 65
        and len(answers) == 13
        and status == {"ok": 1755, "memory_limit": 78, "unissued": 624},
        "outcome coverage",
    )
    return results
