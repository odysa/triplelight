"""Recompute paired timings and integrated layout effects from frozen Linux receipts."""
from hashlib import sha256
import gzip
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
import uuid

from fixture import N, ground_truth

MODES = ("http", "owned", "ids")
FORMATS = {"v5": "RDFIDX05", "shared": "RDFPOS01", "gap": "RDFIDX06",
           "both": "RDFPOS02", "filter": "RDFPOS04", "balance": "RDFPOS06"}
CONTROLS = ("main", "off", "adaptive-decoded", "adaptive-stream", "adaptive-reuse", "adaptive-full")
BOTH = ("off", "adaptive-stream", "adaptive-full")
SMALL = ("01-dense", "03-strided", "16-sparse-pair", "17-mixed", "19-skew-sparse")


def require(value, message):
    if not value:
        raise ValueError(message)


def plans(case):
    full = tuple(ground_truth()[2])
    yield "v5-core", "v5", CONTROLS, full
    if case == "v5":
        layout = tuple(f"{name}-{kind}" for name in ("dense", "sparse", "adaptive") for kind in ("stream", "full"))
        yield "v5-layout", "v5", ("off", *layout), full
        yield "v5-fresh", "v5", ("main", *BOTH), SMALL
    else:
        for store in FORMATS:
            if store != "v5":
                yield store+"-core", store, ("off", "adaptive-decoded", *BOTH[1:]), full
            if store in ("both", "balance"):
                for src in ("plain", "osp", "gap", "all"):
                    yield store+"-source-"+src, store, BOTH, (*SMALL[:2], "05-three", *SMALL[2:])


def check_stores(ledger, layouts, triples):
    stores = ledger["stores"]
    require(set(stores) == layouts, "missing layout")
    ref = stores["v5"]["files"]
    keys = {"MANIFEST", "dictionary.unified", "spo", "pso", "osp", "pos"}
    summary, ordered = {}, {}
    for name, store in stores.items():
        files = store["files"]
        require(files["dictionary.unified"] == ref["dictionary.unified"], "dictionary changed")
        require(set(files) == keys and all(re.fullmatch("[0-9a-f]{64}", f["sha256"])
                and f["size"] > 0 and f["allocated"] > 0 for f in files.values()), "inventory")
        identities = [files[k]["identity"] for k in ("dictionary.unified", "spo", "pso", "pos", "osp")]
        manifest = b"RDFSNAP6\x1d\x00" + bytes.fromhex("".join(identities))
        require(len(manifest) == files["MANIFEST"]["size"] == 170
                and sha256(manifest).hexdigest() == files["MANIFEST"]["sha256"], "manifest contents")
        if name != "v5":
            comp = store["comparison"]
            require(comp["status"] == "ok" and comp["dictionary_sha256"] == ref["dictionary.unified"]["sha256"],
                    "dictionary check failed")
            require(sorted(r["order"] for r in comp["comparisons"]) == ["osp", "pos", "pso", "spo"],
                    "incomplete physical comparison")
            for row in comp["comparisons"]:
                key = row["order"]
                wire = FORMATS[name] if key == "pos" else FORMATS["v5" if name == "shared" else "gap"]
                # The format identity covers the header and directory. The
                # complete-file digest also covers the compressed payload.
                for identity, entry in zip(row["identities"], (ref[key], files[key]), strict=True):
                    require(re.fullmatch("[0-9a-f]{64}", identity)
                            and entry["identity"] == identity,
                            "different directories for the same file")
                require(row["full"] and row["rows"] == row["checked_rows"] == triples
                        and ordered.setdefault(key, row["checked_sha256"]) == row["checked_sha256"]
                        and row["formats"] == ["RDFIDX05", wire]
                        and row["checked_blocks"] == math.ceil(triples/256), "changed frame stream")
        size = sum(f["size"] for f in files.values())
        costs = ledger["usage"][name + "-ingest"]
        info = dict(bytes=size, allocated=sum(f["allocated"] for f in files.values()),
                    pos_bytes=files["pos"]["size"], bytes_per_triple=round(size/triples, 5),
                    rows_per_s=round(triples/costs["seconds"]), **costs)
        summary[name] = info
    return summary


def summarize(samples):
    times = sorted(t for pair in samples.values() for values in pair for t in values)
    stats = {f"p{p}": times[math.ceil(len(times)*p/100)-1] for p in (50, 95, 99)}
    medians = {key: round(median(median(vals) for vals in pair), 9) for key, pair in samples.items()}
    return dict(**stats, calls=len(times), serial_per_s=round(1000*len(times)/sum(times), 3),
                sum_ms=round(sum(medians.values()), 6), ms=medians)


def controls(ledger, label, store, arms, source, isolated, candidate="candidate"):
    r = ledger["panels"][label]
    binaries = {"candidate": ledger["binaries"][candidate]}
    if "main" in arms:
        binaries["main"] = ledger["binaries"]["main"]
    require(r.get("packed_source", "plain") == source
            and r["manifest_sha256"] == ledger["stores"][store]["files"]["MANIFEST"]["sha256"]
            and r["binaries"] == binaries, "physical input drift")
    scope = "fresh process per " + ("query" if isolated else "suite")
    require(r["cache_scope"] == scope and r["os_pages"] == "uncontrolled"
            and r["stats"] is True and r["cache_mib"] == 6144 and r["rayon_threads"] == "4"
            and r["kernel"] == ledger["kernel"] and r["boot"] == ledger["boot"], "controls")
    return r


def measurements(r, names, arms, answers, modes=MODES, turns=2):
    schedule = [(mode, turn, arm) for mode in modes for turn in range(turns) for arm in (arms if turn % 2 == 0 else arms[::-1])]
    samples = {m: {a: {k: [] for k in names} for a in arms} for m in modes}
    first = {m: {a: {k: [] for k in names} for a in arms} for m in modes}
    require(len(r["attempts"]) == len(schedule), "missing attempts")
    for item, (mode, turn, arm) in zip(r["attempts"], schedule):
        require(item["success"] is True and (item["mode"], item["turn"], item["arm"]) == (mode, turn, arm)
                and tuple(item["queries"]) == names, "order, coverage or completion")
        for key, obs in item["queries"].items():
            times, warm = obs["timed_ms"], obs["warmup_ms"]
            require(obs["rows_sha256"] == answers[key] and len(times) == 7 and len(warm) == 2
                    and all(type(t) in (float, int) and math.isfinite(t) and t > 0 for t in times + warm)
                    and math.isclose(median(times), obs["median_ms"], abs_tol=1e-7), "typed answer or clock")
            samples[mode][arm][key].append(times)
            first[mode][arm][key].append(warm[:1])
    traces = r["diagnostics"]
    require(set(traces) == set(arms) - {"main", "off"}
            and all(set(row) == {"pools", *names} for row in traces.values()), "missing diagnostics")
    return samples, first


def panel(ledger, spec):
    label, store, arms, names = spec
    source = label.split("-source-")[1] if "-source-" in label else "plain"
    r = controls(ledger, label, store, arms, source, label.endswith("-fresh"))
    _, n, expected = ground_truth()
    answers = {key: expected[key][1] for key in names}
    require(r["reference"] == dict(items=N, triples=n, answers=answers)
            and r["query_sha256"] == {k: expected[k][0] for k in names}, "query or answer changed")
    samples, _ = measurements(r, names, arms, answers)
    return dict(attempts=len(r["attempts"]), query_visits=len(r["attempts"])*len(names),
                suite_max_rss_kib=ledger["usage"][label]["max_rss_kib"],
                modes={m: {a: summarize(s) for a, s in records.items()} for m, records in samples.items()})


def check(ledger, case):
    require(ledger["format"] == "packed-campaign-v1" and str(uuid.UUID(ledger["boot"])) == ledger["boot"]
            and ledger["build"] == dict(main="crj5", candidate={"v5": "mix1", "joint": "mix6"}[case],
                                        case=case, threads="4"), "wrong campaign")
    require(set(ledger["binaries"]) == {"candidate", "main"}
            and all(set(binset) == {"triplelight", "examples/embedded_bench"}
                    and all(re.fullmatch("[0-9a-f]{64}", v) for v in binset.values())
                    for binset in ledger["binaries"].values())
            and all(ledger["binaries"]["main"][name] != value
                    for name, value in ledger["binaries"]["candidate"].items()), "binary mismatch")
    source, count, _ = ground_truth()
    require(ledger["source"] == source, "graph changed")
    stores = check_stores(ledger, {"v5"} if case == "v5" else set(FORMATS), count)
    design = list(plans(case))
    steps = {"prepare"} | {k for k, *_ in design}
    for store in stores:
        steps.update((store+"-ingest", store+"-verify"))
        if store != "v5":
            steps.add(store+"-check")
    require(set(ledger["panels"]) == {k for k, *_ in design} and set(ledger["usage"]) == steps
            and all(t["exit"] == 0 for t in ledger["usage"].values())
            and sorted(ledger["status"]) == sorted([key, "ok"] for key in steps), "step failure or omission")
    return dict(stores=stores, panels={spec[0]: panel(ledger, spec) for spec in design})


def report(folder):
    result = {}
    for case in ("v5", "joint"):
        raw = (folder / (case+".json.gz")).read_bytes()
        data = json.loads(gzip.decompress(raw))
        current = check(data, case)
        control = (data["boot"], data["binaries"]["main"], data["stores"]["v5"]["files"])
        if case == "v5":
            previous = control
        else:
            require(control == previous, "unmatched baseline")
        result[case] = dict(sha256=sha256(raw).hexdigest(), **current)
    return result


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1])), indent=2))
