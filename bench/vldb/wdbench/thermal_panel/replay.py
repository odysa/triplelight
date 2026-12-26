"""Rebuild the Linux CRJ thermal tables from twelve sealed, public timing archives."""

import argparse
import gzip
from pathlib import Path

from .. import paired_thermal_replay as audit
from .report import render

ROOT = Path(__file__).resolve().parents[3] / "results" / "wd-linux-thermal-01"
CHECKSUMS = "d514f4c6bd18b1234b74dc7688261ad10241123c67cabed88964d0f0187dc3dd"
WORKER = "83eafe4243f60b9a3620b5d4ee3261bd68a6db89"
V3 = "c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504"
ORDER = ("forward", "reverse", "heuristic", "independent", "paired", "meeting")
SCHEDULE = [(mode, policy) for mode in ("ids", "http") for policy in (ORDER if mode == "ids" else ORDER[::-1])]
SETTINGS = dict(
    panel="crj", phase="timing", requested_anchor="baseline", repeats=3, dispatch_log=False,
    reference_sha256=V3, blank_node_check="isolated-v1", timeout_s=60, grace_s=2, startup_timeout_s=300,
    memory_mib=1024, cache_mib=6144, max_rows=100_000, max_bytes=32 << 20, rayon_num_threads="4",
)
require = audit.require


def archive_name(tag):
    return f"thermal-{tag}-01.json.gz"


def checksums(root):
    raw = (root / "SHA256SUMS").read_bytes()
    require(audit.digest(raw) == CHECKSUMS, "changed archive roster")
    pins = {name: digest for digest, name in (line.split() for line in raw.decode().splitlines())}
    require({p.name for p in root.glob("*.json.gz")} == set(pins), "missing or extra thermal archive")
    return pins


def binding(pack, mode, policy, previous):
    """Across-arm checks in addition to the standard per-archive audit."""
    receipt = pack["receipt"]
    require(pack["source_revision"] == WORKER and receipt["crj"] == policy and list(receipt["binaries"]) == [mode]
            and audit.same({k: receipt[k] for k in SETTINGS}, SETTINGS)
            and not {"crj_anchor", "crj_disjoint", "physical"}.intersection(receipt), "different treatment")
    first = pack["series"][0]["before"]
    require(first["start_ns"] > previous, "overlapping or reordered campaigns")
    common = {k: v for k, v in receipt.items() if k not in ("binaries", "crj", "timestamp")}
    inventory = {k: v["bytes"] for k, v in first["files"].items()}
    return common, pack["provenance"], first["page_size"], inventory


def statistics(values):
    ordered = sorted(values)
    return [sum(ordered), *(ordered[(p * len(ordered) - 1) // 100] for p in (50, 95, 99))]


def cohort(cases, shared, mode):
    """Keep an entire matched series or the entire capped series, including blocked slots."""
    matched = []
    for case in cases:
        require(case["startup_verified"] and case["observed_cold"], "unexpected launch state")
        calls = case["attempts"]
        if case["case"] in shared:
            require(all(c.get("reference") == "match" for c in calls)
                    and [c["window"] for c in calls] == ["initial", "warm", "warm", "warm"],
                    "unmatched attempt in paired cohort")
            matched.append(calls)
        elif mode == "ids":
            require(all(c["status"] == "oversized_rows" for c in calls)
                    and [c["window"] for c in calls] == ["initial"] + ["repeat_after_failure"] * 3,
                    "different row-cap series")
        else:
            require([c["status"] for c in calls] == ["oversized_bytes"] + ["blocked"] * 3,
                    "different byte-cap series")
    require([c["case"] for c in cases if c["case"] in shared] == shared, "different paired cases")
    return matched


def aggregate(pack, summary, pin, mode, shared, bags):
    group = summary["modes"][mode]
    cases = group["cases"]
    hits = cohort(cases, shared, mode)
    statuses = group["statuses"]
    samples = [entry["sample"] for entry in pack["samples"] if "sample" in entry]
    count_matches = sum(s["id_rows"] == bags[s["case"]][0] for s in samples if s["status"] == "oversized_rows")
    require(count_matches == statuses["oversized_rows"], "different count on a refused answer")
    counts = dict(
        planned=group["planned"], attempted=group["attempted"], verified=group["reference"]["match"],
        blocked=statuses["blocked"], oversized_rows=statuses["oversized_rows"],
        oversized_bytes=statuses["oversized_bytes"], count_matches=count_matches,
        repeat_after_failure=group["windows"]["repeat_after_failure"],
        aborted=sum(bool(s.get("aborted")) for s in samples), timeouts=statuses["timeout"] + statuses["client_timeout"],
        zero_page_starts=group["observed_cold"],
    )
    result = dict(archive_sha256=pin, receipt_sha256=summary["receipt_sha256"])
    for name, calls in (("first", [a[0] for a in hits]), ("warm", [c for a in hits for c in a[1:]])):
        result[f"{name}_wall_ns"] = statistics(c["wall_ns"] for c in calls)
        result[f"{name}_native_ns"] = statistics(c["mode_ns"] for c in calls)
    result.update(
        counts=counts, startup_ns=statistics(c["startup_ns"] for c in cases),
        worker_lifetime_ns=sum(s["stopped_ns"] - s["begin_ns"] for s in pack["series"]),
        all_requests_wall_ns=sum(s["wall_ns"] for s in samples),
        cap_wall_ns=sum(s["wall_ns"] for s in samples if s["reference"] == "incomplete"),
        peak_bytes=max(c["peak_bytes"] for c in cases),
        cgroup_events=[sum(w["final"][k] for w in pack["workers"]) for k in ("max_events", "oom", "oom_kill")],
        warm_case_wall_ns=[sum(c["wall_ns"] for c in a[1:]) for a in hits],
        warm_round_wall_ns=[sum(a[j]["wall_ns"] for a in hits) for j in range(1, 4)],
    )
    require(sum(result["warm_case_wall_ns"]) == sum(result["warm_round_wall_ns"]) == result["warm_wall_ns"][0]
            and result["all_requests_wall_ns"] == result["cap_wall_ns"] + result["first_wall_ns"][0]
            + result["warm_wall_ns"][0], "request accounting")
    return result


def derive(root):
    pins = checksums(root)
    bags, _, _ = audit.graph.reference_data(SETTINGS["blank_node_check"], V3)
    campaigns, attempts = {}, []
    previous, common = 0, None
    for mode, policy in SCHEDULE:
        tag = ("Pi-" if mode == "ids" else "Ph-") + policy
        name = archive_name(tag)
        raw = (root / name).read_bytes()
        summary = audit.check(raw, pins[name])
        # The standard summary omits lifetime, final cgroup counters and refused ID counts.
        pack = audit.parse(gzip.decompress(raw))
        current = binding(pack, mode, policy, previous)
        if common is None:
            common = current
            settings, provenance, _, _ = common
            keys = list(settings["query_sha256"])
            shared = [q for q in keys if bags[q][0] <= settings["max_rows"]]
            require(len(shared) == 9 and set(keys) - set(shared) == {"c2rpqs/143"}, "different row-cap cohort")
        require(audit.same(current, common), "different store, workers, boot or controls")
        previous = pack["series"][-1]["after"]["end_ns"]
        attempts.extend(pack["samples"])
        campaigns[tag] = aggregate(pack, summary, pins[name], mode, shared, bags)
    agreement = audit.consistency(keys, attempts)
    require(agreement["consistent"] == len(shared) and not agreement["conflicts"], "cross-arm disagreement")
    return dict(
        format="wdbench-thermal-panel-v1", worker_revision=WORKER,
        registration_sha256=settings["case_list_sha256"], v3_sha256=settings["reference_sha256"],
        manifest_sha256=settings["manifest_sha256"], binaries=provenance["binaries"],
        cases=keys, reference_rows=[bags[q][0] for q in keys], shared=shared, arms=campaigns,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write both derived files into a new directory instead of comparing")
    args = parser.parse_args()
    panel = derive(ROOT)
    generated = {"panel.json": audit.encoded(panel), "report.md": render(panel).encode()}
    if args.out:
        args.out.mkdir()
    for name, content in generated.items():
        if args.out:
            (args.out / name).write_bytes(content)
        else:
            require((ROOT / name).read_bytes() == content, f"{name} differs from the audited archives")


if __name__ == "__main__":
    main()
