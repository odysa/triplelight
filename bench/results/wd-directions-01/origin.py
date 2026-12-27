"""Rebuild the public, historical WDBench CRJ scope without input queries."""

from collections import Counter
import csv
import gzip
import hashlib
import io
import json

FULL = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
GATE = "3a1a1a09571d6b3e4a863e248e21a55375d9b730fa86074139b74acd5a9d891a"
STORE = "6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"
OBSERVER = "25b1457a6c0e9e54d1c515c24a7c83a0874c8b4f"
PINS = {
    "bench/results/crj-corpus/full-crjobserve-ids-observe.json.gz": "ac3fd5de9e128f90702004d70ae67f238fda82b810a3e6009fc5ee6c5afae19c",
    "bench/results/crj-corpus/gate-crjobserve-ids-observe.json.gz": "03f7f27b29ffab93e83f658f10c3947d9aea0f87b4ead2426eefca9378fa44b4",
    "bench/results/crj-corpus/summary.json": "0a6b3166f0e691b6ba06a88d427ccbc7ca7e1aaae7f5a4809f7dd851789eb7d6",
    "bench/results/crj-reference/static.json": "737100c1afa2a9c7948f046bf35e4066f266f70587db5ef9538e648885ffc0f1",
    "bench/vldb/wdbench/paired_cases/crj.json": "2c8085b0604c0a6ba47d00ceac0c0c2a0b8236d5c5c2bbaf8df82a2cce440811",
    "docs/vldb/wd-funnel/intents.tsv": "07ae1b603b42ba78a1780f94a2804c2ea806359ac80855b37b7878db4bb34d5d",
    "bench/results/wd-output-limits/coverage.json": "03a06529c1b3f7b8d9f151e7677cac9f411ed0d10d36ce2eecbc9ee9c32ed0fc",
}
GROUPS = ("eligible", "other_candidate", "other_recorded", "other_unrecorded")
CATEGORIES = {"single_bgps": 280, "multiple_bgps": 681, "opts": 498, "paths": 660, "c2rpqs": 539}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(doc):
    return (json.dumps(doc, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def keys(gate=False):
    def rank(k):
        return digest(k.encode("ascii"))

    selected = []
    for family, n in CATEGORIES.items():
        seq = sorted((f"{family}/{i}" for i in range(1, n + 1)), key=rank)
        selected.extend(seq[:6] if gate else seq)
    return sorted(selected, key=rank)


def read(repo, suffix):
    (name,) = [k for k in PINS if k.endswith(suffix)]
    raw = (repo / name).read_bytes()
    require(digest(raw) == PINS[name], "public witness digest " + name)
    return raw


def observer(repo, summary, gate):
    suffix = ("gate" if gate else "full") + "-crjobserve-ids-observe"
    raw = gzip.decompress(read(repo, suffix + ".json.gz"))
    require(digest(raw) == summary["packs_sha256"][suffix], "summary does not bind observer")
    pack = json.loads(raw)
    require(
        pack["format"] == "crj-corpus-v1"
        and pack["tag"] == suffix
        and pack["build"]["source"] == OBSERVER
        and pack["flags"] == {"crj": "observe", "dispatch_log": True},
        "observer identity",
    )
    evidence = pack["evidence"]
    require(
        evidence["manifest_sha256"] == (GATE if gate else FULL)
        and evidence["base_sha256"] == STORE
        and evidence["graph"] == "derived-55-v1",
        "historical store or schedule",
    )
    batches = pack["observations"]
    outcomes = evidence["modes"]["ids"]["outcomes"]
    require(list(batches) == list(outcomes) == keys(gate), "observer assignment order")
    eligible, reasons, seen, states = {}, Counter(), {}, Counter()
    for key, records in batches.items():
        for b in records:
            require(
                b["strategy"] == "observe"
                and b["v"] == 1
                and not b["fallback"]
                and b["eligible"] is (b["reason"] == "eligible")
                and all(b[k] == 0 for k in ("events", "edges", "seeks", "rounds", "scheduler_ns")),
                "ambiguous or paid dispatch",
            )
            reasons[b["reason"]] += 1
            if b["eligible"]:
                require(
                    key not in eligible
                    and b["predicate_known"]
                    and not b["inverse"]
                    and 0
                    < max(b["sources"], b["targets"])
                    <= b["pairs"]
                    <= min(b["rows"], b["sources"] * b["targets"]),
                    "eligible batch",
                )
                eligible[key] = {k: b[k] for k in ("rows", "sources", "targets", "pairs", "plus")}
        if records:
            seen[key] = [b["reason"] for b in records]
        kind = "eligible" if key in eligible else "declined" if records else "no_record"
        value = outcomes[key]
        states[kind + "/" + ("ok" if isinstance(value, list) else value)] += 1
    return (
        eligible,
        seen,
        outcomes,
        dict(
            total=len(outcomes),
            with_record=len(seen),
            no_record=len(outcomes) - len(seen),
            declined_only=len(seen) - len(eligible),
            eligible=len(eligible),
            batches=sum(reasons.values()),
            reasons=reasons,
            dispositions=states,
        ),
    )


def partition(scope):
    eligible = set(scope["eligible"])
    other = set(scope["other_candidate"])
    seen = set(scope["recorded"])
    require(not eligible & other and eligible <= seen and seen | other <= set(keys()), "cohort keys")
    groups = {}
    for k in keys():
        groups[k] = (
            GROUPS[0] if k in eligible else GROUPS[1] if k in other else GROUPS[2] if k in seen else GROUPS[3]
        )
    require(Counter(groups.values()) == dict(zip(GROUPS, (10, 7, 227, 2414))), "disjoint counts")
    return groups


def extract(repo):
    summary = json.loads(read(repo, "summary.json"))
    observed, records, results, full = observer(repo, summary, False)
    gate_active, gate_seen, _, gate = observer(repo, summary, True)
    require(
        not gate_active
        and not set(keys(True)) & observed.keys()
        and all(records.get(k, []) == gate_seen.get(k, []) for k in keys(True)),
        "gate difference",
    )
    static = json.loads(read(repo, "static.json"))
    require(static["manifest_sha256"] == FULL and list(static["records"]) == keys(), "static schedule")
    candidates = [k for k, row in static["records"].items() if set(row["sites"]) & {"star/both", "plus/both"}]
    require(
        set(candidates) == {k for k, v in static["selection"].items() if v == "candidate"}
        and len(candidates) == 17
        and not set(keys(True)) & set(candidates),
        "static candidate definition",
    )
    panel = json.loads(read(repo, "paired_cases/crj.json"))
    census = read(repo, "intents.tsv")
    coverage = read(repo, "wd-output-limits/coverage.json")
    require(
        panel["panel"] == "crj"
        and panel["full_manifest_sha256"] == FULL
        and panel["intents_sha256"] == digest(census)
        and panel["coverage_sha256"] == digest(coverage),
        "registration linkage",
    )
    rows = list(csv.DictReader(io.StringIO(census.decode()), delimiter="\t"))
    require(
        [r["case"] for r in rows] == keys()
        and [r["case"] for r in rows if "eligible/" in r["observer"]]
        == list(panel["query_sha256"])
        == list(observed)
        == summary["observation"]["active"],
        "preflight, registration and public classification disagree",
    )
    missing = {k: results[k] for k in candidates if k not in observed}
    require(
        missing == summary["observation"]["missing"]
        and set(missing.values()) == {"memory_limit"}
        and not summary["observation"]["unexpected"],
        "unresolved candidate scope",
    )
    for k, row in observed.items():
        row["status"] = "ok" if isinstance(results[k], list) else results[k]
        row["query_sha256"] = panel["query_sha256"][k]
    require(
        [k for k, r in observed.items() if r["status"] != "ok"] == ["c2rpqs/143"]
        and observed["c2rpqs/143"]["status"] == "timeout",
        "historical censoring",
    )
    doc = dict(
        format="wdbench-direction-scope-v1",
        source=OBSERVER,
        suite_sha256=FULL,
        gate_sha256=GATE,
        pins=PINS,
        gate=gate,
        full=full,
        static_candidates=candidates,
        eligible=observed,
        other_candidate=missing,
        recorded=records,
    )
    doc["disjoint"] = Counter(partition(doc).values())
    doc["eligible_batch_sums"] = {k: sum(b[k] for b in observed.values()) for k in ("rows", "pairs")}
    return doc
