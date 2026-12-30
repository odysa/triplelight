# Trace invariants from the sealed acquisition kit, adapted to the offline record API.
"""Dispatch invariants and a closed vocabulary for releasable plan lines."""

import re

import contract as p
from contract import require

OUTCOMES = ("used", "shape", "unsupported")
PROVIDER = tuple("page_weighted_" + k for k in ("outer", "groups", "slots", "windows", "scratch"))
FRONTIER = tuple("page_frontier_" + k for k in ("labels", "rows", "slots"))
DENIAL = "page_weighted_scratch_denied"
AUDIT = ("page_suffix_fetched", "page_suffix_examined")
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
    *AUDIT,
    *PROVIDER,
    *FRONTIER,
)
NUMBERS = WORK + ("us", "out", "in", "patterns")
ENUM = {
    "page_weighted": OUTCOMES,
    "page_mode": ("rank", "profile", "suffix", "weighted", "weighted-sparse"),
    "order": ("0,1", "1,0"),
    DENIAL: ("true", "false"),
}
STATIC = {"strategy": "factor-page", "fused": "slice-project-bgp", "cardinality": "page"}
PREFIX = b"plan_trace strategy=factor-page "


def verify_provider(t, mode, ref):
    keys = {k for k in t if k.startswith(("page_weighted", "page_frontier"))}
    sparse = mode == "weighted-sparse"
    if not sparse and mode != "weighted":
        require(not keys, "weighted trace on another policy")
        return
    state = t.get("page_weighted")
    require(state in OUTCOMES, "weighted dispatch missing")
    if state != "used":
        require(keys == {"page_weighted"}, "weighted counters on refusal")
        return
    required = {"page_weighted", *PROVIDER}
    if sparse:
        required.update((DENIAL, *FRONTIER))
    require(keys == required, "weighted counter schema")
    outer, groups, slots, windows, scratch = (p.integer(t[k], 0, (1 << 64) - 1) for k in PROVIDER)
    require(
        all(t[k] == 0 for k in ("page_runs", "page_inner_ranges", "page_rank_reads", "page_rank_ids")),
        "weighted result mixed with rectangle work",
    )
    require(
        scratch % 16 == 0
        and groups >= scratch // 16
        and slots >= windows
        and bool(slots) == bool(windows),
        "weighted window accounting",
    )
    require(not t["out"] or outer > 0, "weighted output without outer work")
    require(t["out"] or not windows, "weighted windows on an exhausted page")
    if not sparse:
        require(bool(windows) == bool(scratch), "weighted workspace without window")
        return
    require(t[DENIAL] in ENUM[DENIAL], "weighted scratch verdict")
    if t[DENIAL] == "true":
        require(not scratch and groups > 0, "weighted scratch denial accounting")
    labels, hits, probes = (p.integer(t[k], 0, (1 << 64) - 1) for k in FRONTIER)
    require(
        bool(labels) == bool(hits) == bool(probes) and probes >= max(hits, labels),
        "frontier posting accounting",
    )
    # The heap and the address windows share one reservation. A heap-only
    # call can request scratch without performing any address windows.
    require(
        bool(scratch) == bool(windows or hits) and labels <= scratch // 16,
        "frontier workspace accounting",
    )
    if hits:
        # The first occurrence was expanded directly before any gap. A
        # P106 self-join's two aliases share one relation and cannot switch.
        require(hits < t["out"] and hits < outer and ref["id"] != "155", "frontier hit accounting")


def verify_suffix(t, mode, ref, strict):
    fields = {k for k in t if k.startswith("page_suffix")}
    if mode != "suffix":
        require(not fields, "suffix trace on another policy")
        return
    used = p.integer(t["page_suffix_used"], 0, 1)
    admitted = p.integer(t["page_suffix_rows"], 0, 8 * 4096)
    seeks = p.integer(t["page_suffix_seeks"], 0, 64)
    require(("page_suffix_weight" in t) == bool(used), "suffix acceptance marker")
    audited = all(k in t for k in AUDIT)
    require(audited or not strict and not any(k in t for k in AUDIT), "suffix audit counters incomplete")
    if audited:
        fetched, examined = (p.integer(t[k], 0, (1 << 64) - 1) for k in AUDIT)
        # The first rejected batch or failed lookup terminates the trial.
        # Only one of these two differences can be positive.
        require(
            examined <= admitted <= fetched
            and bool(examined) == bool(admitted)
            and (fetched == admitted or examined == admitted),
            "suffix audit accounting",
        )
        require(not used or examined == fetched, "suffix accepted incomplete scan")
        require(not fetched or seeks, "suffix fetch without seek")
    gap = ref["total"] - ref["offset"]
    if seeks or admitted or used:
        require(
            t["page_profile_complete"] and 1 <= gap <= 4096 and seeks > 0, "uncertified suffix trial"
        )
    if used:
        weight = p.integer(t["page_suffix_weight"], 1, ref["total"])
        require(gap <= weight and admitted > 0, "uncertified suffix")


def route(diag):
    """Evidence from the separate traced run. Timed calls have no trace."""
    if not diag["ok"]:
        return "failed_diagnostic"
    arm = diag["job"]["arm"]
    if arm not in p.PROVIDERS:
        return p.policy(arm)
    t = diag["details"][0]["trace"]
    if t["page_weighted"] != "used":
        return "fallback_" + t["page_weighted"]
    window = t["page_weighted_windows"] > 0
    if arm == p.WEIGHTED:
        return "weighted_window" if window else "weighted_no_window"
    if t[DENIAL] == "true":
        return "sparse_denied"
    if t["page_frontier_rows"]:
        return "sparse_window_frontier" if window else "sparse_frontier"
    return "sparse_window" if window else "sparse_direct"


def clean(t):
    if not t:
        return {}
    out = {"active": t.get("active") is True}
    for key, values in ENUM.items():
        if t.get(key) in values:
            out[key] = t[key]
    for name in NUMBERS:
        if type(t.get(name)) is int and 0 <= t[name] < (1 << 128):
            out[name] = t[name]
    return out


def safe_line(line):
    """Allow known ASCII tokens only. Retain the engine's exact byte order."""
    if not line.startswith(PREFIX) or len(line) > 4096 or not line.endswith(b"\n"):
        return False
    try:
        fields = p.unique([z.split("=", 1) for z in line[:-1].decode("ascii").split(" ")[1:]])
    except (ValueError, TypeError):
        return False
    if not all(fields.get(k) == v for k, v in STATIC.items()):
        return False
    for k, v in fields.items():
        if k in NUMBERS:
            if not re.fullmatch(r"0|[1-9][0-9]{0,38}", v) or int(v) >= (1 << 128):
                return False
        elif k not in STATIC and (k not in ENUM or v not in ENUM[k]):
            return False
    return True


def capture(raw):
    """Bind the private diagnostic stderr slice even when text is withheld."""
    info = dict(log_bytes=len(raw), log_sha=p.digest(raw), scope="digest" if raw else "empty")
    if len(raw) <= 65536:
        matches = [s for s in raw.splitlines(keepends=True) if s.startswith(PREFIX)]
        if len(matches) == 1 and safe_line(matches[0]):
            line = matches[0]
            info.update(
                scope="verbatim" if line == raw else "excerpt",
                line=line.decode("ascii"),
                line_sha=p.digest(line),
            )
    return info


def validate(info):
    require(
        type(info) is dict and info.get("scope") in ("verbatim", "excerpt", "digest", "empty"),
        "diagnostic trace scope",
    )
    scope = info["scope"]
    size = p.integer(info["log_bytes"], 0, (1 << 63) - 1)
    require(
        type(info["log_sha"]) is str and re.fullmatch("[0-9a-f]{64}", info["log_sha"]), "trace digest"
    )
    fields = {"scope", "log_bytes", "log_sha"}
    if scope in ("verbatim", "excerpt"):
        require(
            set(info) == fields | {"line", "line_sha"} and type(info["line"]) is str,
            "trace release fields",
        )
        raw = info["line"].encode("ascii")
        require(safe_line(raw) and info["line_sha"] == p.digest(raw), "disallowed trace line")
        if scope == "verbatim":
            require(info == capture(raw), "trace identity")
        else:
            require(len(raw) < size <= 65536, "trace excerpt")
    else:
        require(set(info) == fields and (scope == "empty") == (size == 0), "trace withheld fields")
        if scope == "empty":
            require(info == capture(b""), "empty trace")


def trace(job, ref, raw):
    lines = raw.decode().splitlines()
    if job["phase"] == "timed":
        require(not raw, "stderr during timing")
        return {}
    require(all(line.startswith("plan_trace ") for line in lines), "unexpected diagnostic log")
    hits = [x for x in lines if x.startswith("plan_trace strategy=factor-page ")]
    require(len(hits) <= 1, "duplicate page trace")
    if not hits:
        return dict(active=False)
    fields = p.unique([tok.split("=", 1) for tok in hits[0].split(" | ")[0].split()[1:]])
    for k, v in fields.items():
        if re.fullmatch("[0-9]+", v):
            fields[k] = int(v)
    return dict(active=True, **fields)


def verify_path(job, ref, row, strict=False):
    if job["phase"] != "diag":
        return
    t = row["trace"]
    mode = p.ARMS[job["arm"]]
    require(t["active"] == (mode is not None), "activation mismatch")
    if not mode:
        require(not any(k.startswith("page_") for k in t), "unexpected page trace on off arm")
        return
    require(
        t["strategy"] == "factor-page"
        and t["page_mode"] == mode
        and t["fused"] == "slice-project-bgp"
        and t["cardinality"] == "page"
        and t["patterns"] == 2
        and t["in"] == 1,
        "wrong page strategy",
    )
    require(
        t["out"] == row["rows"]
        and t["page_first"] in row["roles"]
        and t["page_skipped"] == min(ref["offset"], ref["total"]),
        "wrong rank or skip",
    )
    for name in (
        "page_runs",
        "page_inner_ranges",
        "page_allocations",
        "page_rank_ids",
        "page_rank_reads",
    ):
        p.integer(t[name], 0, (1 << 63) - 1)
    require(
        t["page_rank_ids"] <= row["rows"] and (t["page_rank_reads"] == 0) == (t["page_rank_ids"] == 0),
        "rank coverage",
    )
    if "order" in t:
        require(
            t["order"] in ("0,1", "1,0") and int(t["order"][0]) == t["page_first"],
            "preflight plan order",
        )
    verify_provider(t, mode, ref)
    if mode not in ("profile", "suffix"):
        require(
            not any(k.startswith(("page_profile_", "page_merge_")) for k in t),
            "unexpected profile trace on this arm",
        )
    if mode in ("profile", "suffix"):
        for key in ("page_merge_runs", "page_merge_rows", "page_merge_retired"):
            p.integer(t[key], 0, (1 << 63) - 1)
        require(t["page_merge_retired"] in (0, 1), "retirement")
        for field in ("bytes", "hits", "points", "build_reads"):
            p.integer(t["page_profile_" + field], 0, (1 << 64) - 1)
        complete = p.integer(t["page_profile_complete"], 0, 1)
        require(("page_profile_total" in t) == bool(complete), "profile certification marker")
        if complete:
            require(t["page_profile_total"] == ref["total"], "profile cardinality mismatch")
        require(
            t["page_profile_bytes"] % 8 == 0
            and t["page_profile_hits"] + t["page_profile_points"] <= t["page_runs"],
            "profile counters",
        )
    verify_suffix(t, mode, ref, strict)
