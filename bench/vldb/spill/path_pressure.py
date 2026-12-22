"""A frozen-receipt audit of path pressure before any new graph experiment.

No query text or graph data is read. A separate syntax pass can use the
same unresolved keys. Do not infer a successful answer from eligibility,
a missing diagnostic, a lower bound of zero or a widened execution.
"""
from collections import Counter
import gzip
import json
from math import prod

from .selection import CAMPAIGNS, CAP, MAX_BYTES, ROOT, STORE, digest, references, require, signature

SIMPLE = {"star", "plus", "inverse_star", "inverse_plus"}
MANIFEST = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
LIMITS = dict(max_rows=CAP, max_bytes=MAX_BYTES, timeout_s=60, grace_s=2)


class Archive:
    def __init__(self):
        self.hashes = {}

    def read(self, name, expected=None):
        raw = (ROOT/name).read_bytes()
        self.hashes[name] = digest(raw)
        if name.endswith(".gz"):
            raw = gzip.decompress(raw)
        if expected is not None:
            require(digest(raw) == expected, "changed input")
        if name.endswith(".jsonl"):
            return list(map(json.loads, raw.splitlines()))
        return json.loads(raw)


def selected(source):
    original, mapped, _ = references()
    members = []
    for mode, sha in CAMPAIGNS.items():
        arm = source.read(f"vldb-wave75/sweep7-{mode}.json", sha)
        outcomes = arm["modes"][mode]["outcomes"]
        require(arm["base_sha256"] == STORE and arm["manifest_sha256"] == MANIFEST
                and arm["limits"] == LIMITS and arm["budgets"]["memory_mib"] == 1024, "base changed")
        require(len(outcomes) == 2658 and outcomes.keys() == mapped.keys(), "incomplete sweep")
        members.append({k for k, v in outcomes.items() if v == "memory_limit"})
    require(len(members[0]) == 750 and members[0] == members[1], "memory refusal cohort changed")
    keys = sorted(k for k in members[0] if k.partition("/")[0] in ("paths", "c2rpqs")
                  and mapped[k] in ("timeout", "client_timeout"))
    require(len(keys) == 74, "unexpected denominator")
    for name in ("original", "derived"):
        source.read(f"vldb-wave75/{name}.json")
    return keys, Counter((original[k]+" / "+mapped[k]) for k in keys)


def repeat(source, keys, sweeps):
    traces = {}
    for tag, sha in sweeps.items():
        data = source.read(f"crj-corpus/{tag}.json.gz", sha)
        pack = data["evidence"]
        mode = tag.split("-")[2]
        require(pack["manifest_sha256"] == MANIFEST and pack["base_sha256"] == STORE
                and pack["limits"] == LIMITS and pack["budgets"]["memory_mib"] == 1024,
                "changed CRJ configuration")
        outcomes = pack["modes"][mode]["outcomes"]
        require(all(outcomes[k] == "memory_limit" for k in keys), "failed to repeat refusal")
        if mode == "ids" and tag.endswith("-observe"):
            traces = data["observations"]
            require(traces.keys() == outcomes.keys(), "missing observation slot")
    require(len(sweeps) == 5 and traces, "missing full-corpus evidence")
    return traces


def answers(source, keys, memory):
    """Recheck the referenced typed answers, row counts and blank-node exception."""
    typed = {}
    independently_over = set()
    blanks = set()
    for name, sha in memory["refs"].items():
        data = source.read(name+".json", sha)
        rows = data.get("answers", data.get("rows"))
        for key in keys:
            if key not in rows:
                continue
            item = rows[key]
            if isinstance(item, list):
                typed[key] = item
            elif isinstance(item, dict) and item.get("bag", {}).get("blank_nodes"):
                require(item["rows"] <= CAP, "blank over cap")
                blanks.add(key)
            else:
                size = item if isinstance(item, int) else item["rows"]
                require(size == memory["references"][key]["rows"] and size > CAP, "bad independent count")
                independently_over.add(key)
    tail = source.read("wdbench-hdt-tail/verified.json")
    extra = source.read("wdbench-hdt-tail/answers.json", tail["answers"])
    for key in keys:
        if key in extra:
            require(key not in typed or extra[key] == typed[key], "independent disagreement")
            typed[key] = extra[key]
    require(all(n <= CAP and len(sha) == 64 for n, sha in typed.values()), "wrong typed reference")
    return typed, independently_over, blanks


def category(shape, evidence):
    labels = {site.partition("/")[0] for site in shape["sites"] if site.endswith("/both")}
    eligible = "simple_both" if labels & SIMPLE else "other_both" if labels else "no_both"
    record = "absent"
    if evidence:
        require(len(evidence) == 1 and evidence[0]["strategy"] == "observe", "unexpected batch count")
        record = "eligible" if evidence[0]["eligible"] else evidence[0]["reason"]
    return eligible, record


def classify(source):
    keys, clocks = selected(source)
    plan = source.read("runtime-accounting/stream/real-plan.json")
    require(plan["census"]["counts"]["excluded_scope_safe"] == 2658, "blocking scope changed")
    static = source.read("crj-reference/static.json")
    require(static["manifest_sha256"] == MANIFEST, "different syntax manifest")
    memory = source.read("crj-corpus/memory/summary.json")
    data = source.read("crj-corpus/memory/proofs.json.gz", memory["evidence_sha256"])
    require(data["source_manifest_sha256"] == MANIFEST, "changed proof corpus")
    traces = repeat(source, keys, data["sweeps"])
    typed, over, blanks = answers(source, keys, memory)
    results = {}
    for key in keys:
        record = static["records"][key]
        estimate, event = category(record, traces[key])
        valid = static["selection"].get(key) == "candidate"
        require(valid == (estimate == "simple_both"), "changed candidate rule")
        proof = data["proofs"][key]
        shape = proof["shape"]
        require(shape["paths"] and not proof["bounded"]["exact"], "expected path lower bound")
        factors = proof["bounded"]["factors"]
        method = memory["labels"][key]
        same_store = method in ("mandatory_or_edge", "star_witness", "identity_witness")
        require(same_store == (shape["identity"] or prod(factors) > CAP), "proof class mismatch")
        known = int(key in typed)+int(key in blanks)+int(key in over or same_store)
        require(known <= 1, "conflicting outcomes")
        case = ("independent_over" if key in over else "index_over" if same_store else
                "independent_typed" if key in typed else "blank" if key in blanks else "unresolved")
        results[key] = dict(family=key.partition("/")[0], case=case, method=method,
                            static=estimate, event=event, same_store=same_store,
                            sites=record["sites"], components=shape["components"],
                            large_zero=max(factors)>CAP and min(factors)==0)
    return results, clocks, typed


def eligible_subsets(rows):
    unresolved = {k: v for k, v in rows.items() if v["case"] == "unresolved"}
    split = {k: v for k, v in unresolved.items() if v["components"] > 1}
    fixed = {k: v for k, v in split.items() if "star/fixed" in v["sites"]}
    return unresolved, split, fixed


def trials(source, rows, typed):
    result = {}
    for series, tag, broad in (
        ("extensions", "timing-crj6-crj9", False), ("v3", "bridgeTime-crj467-domain3", True)
    ):
        for mode in ("ids", "http"):
            bundle = source.read(f"crj-corpus/{series}/{tag}-{mode}.json.gz")["files"]
            meta = json.loads(bundle["manifest.json"])
            caps = (1_000_000, 536870912, 180) if broad else (CAP, MAX_BYTES, 60)
            require(meta["mode"] == mode and meta["store"] == STORE and meta["memory_mib"] == 1024
                    and (meta["max_rows"], meta["max_bytes"], meta["timeout_s"]) == caps,
                    "trial limits changed")
            attempts = [r for r in map(json.loads, bundle["samples.jsonl"].splitlines()) if r["id"] in rows]
            for sample in attempts:
                if sample["status"] == "ok":
                    require(sample["typed"] == typed[sample["id"]], "different independent typed answer")
            result[series+"_"+mode] = dict(
                wider=broad, calls=len(attempts), labels=len({r["id"] for r in attempts}),
                outcomes=Counter(r["arm"]+"/"+r["status"] for r in attempts),
                verified_labels=len({r["id"] for r in attempts if r["status"] == "ok"}),
            )
    meta, *local = source.read("vldb-bound-selection/unary.jsonl")
    require(meta["limits"]["standard"] == [CAP, MAX_BYTES], "changed local caps")
    cells = [s for s in local if s["case"] in rows]
    for cell in cells:
        require(cell["budget_mib"] == 1024 and cell["limits"] == "standard", "changed local quota")
        if cell["status"] == "ok":
            require(cell["typed"] == typed[cell["case"]], "unverified local answer")
    result["local_unary"] = dict(calls=len(cells), labels=len({r["case"] for r in cells}),
                                  outcomes=Counter(r["arm"]+"/"+r["status"] for r in cells))
    return result


def describe(records):
    return dict(total=len(records), **{name: Counter(r[name] for r in records.values())
                                       for name in ("family", "case", "method", "static", "event")})


def report():
    source = Archive()
    rows, clocks, typed = classify(source)
    unresolved, split, fixed = eligible_subsets(rows)
    single = {k: v for k, v in fixed.items() if v["sites"] == ["star/fixed"]}
    other = trials(source, rows, typed)
    return dict(
        format="frozen-path-pressure-v1", manifest=MANIFEST, base=STORE,
        evidence=source.hashes, ordered_sha256=signature(sorted(rows.items())),
        unmodified_scope=0, five_repeated_sweeps=len(rows)*5, jena_original_mapped=clocks,
        all=describe(rows), independent_and_index_over=sum(r["same_store"] and r["case"]=="independent_over"
                                                        for r in rows.values()),
        paths=describe({k:v for k,v in rows.items() if v["family"]=="paths"}),
        c2rpqs=describe({k:v for k,v in rows.items() if v["family"]=="c2rpqs"}),
        unresolved=describe(unresolved), disconnected=describe(split), fixed_star=describe(fixed),
        single_fixed=describe(single), large_factor_zero_partner=sum(v["large_zero"] for v in split.values()),
        cross=Counter(r["static"]+"/"+r["event"] for r in rows.values()), trials=other,
    )


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
