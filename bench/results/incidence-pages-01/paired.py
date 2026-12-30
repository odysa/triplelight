"""Recalculate paired measurements from a sealed panel extract."""

from collections import Counter, defaultdict
from math import isclose
from statistics import median

from evidence import identity as identify, json_read, read_csv, require as need, stats


def load(path):
    qa = json_read(path / "qa.json")
    plan = path.parent / "plan.json"
    need(identify(plan) == qa["plan"] and qa["complete"], "Plan hash or completion")
    p = json_read(plan)
    need(set(p["cases"]) == {"155", "158"}, "Expected both predicate extracts")
    need(p["width"] == 127 and p["calls"] == 4, "Expected width 127 and 4 calls")
    files = {"qa.json": identify(path / "qa.json"), "plan.json": qa["plan"]}
    data = {}
    for t in ("calls", "contrasts", "pages", "processes", "runs", "summary"):
        name = t + ".csv"
        files[name] = identify(path / name)
        data[t] = read_csv(path / name)
        need(len(data[t]) == qa["rows"][t], f"{t} coverage")
    need(qa["statuses"] == {"ok": len(p["jobs"])}, "Incomplete panel")
    need(len(p["jobs"]) == len(data["runs"]), "Missing slots")
    need(not p["order_checks"], "This audit covers panels without six-order checks")
    return p, data, files


def groups(rows, *keys):
    grouped = defaultdict(list)
    for row in rows:
        grouped[tuple(row[k] for k in keys)].append(row)
    return grouped


def one(grouped, *key):
    need(len(grouped[key]) == 1, f"Nonunique key {key}")
    return grouped[key][0]


def equal(a, b, label):
    need(isclose(float(a), float(b), rel_tol=1e-12), f"{label} got {a} expected {b}")


def check_schedule(p, t):
    need(
        len(p["jobs"]) == 50 and len(set(p["arms"])) == 5 and p["design"] == "latin",
        "Expected two five-arm Latin squares",
    )
    jobs = {j["slot"]: j for j in p["jobs"]}
    for tab in ("processes", "pages", "calls", "contrasts"):
        for rec in t[tab]:
            need(
                rec["slot"] in jobs and all(rec[k] == str(v) for k, v in jobs[rec["slot"]].items()),
                "Job columns differ",
            )
    for job, row in zip(p["jobs"], t["runs"], strict=True):
        need(all(str(value) == row[key] for key, value in job.items()), "Schedule mismatch")
        need(row["status"] == "ok" and not row["errors"], "Incomplete run")
    blocks = groups(t["runs"], "case", "round", "block")
    for b in blocks.values():
        need(sorted(x["arm"] for x in b) == sorted(p["arms"]), "Block unbalanced")
    runs = groups(t["runs"], "case", "arm")
    for key, rs in runs.items():
        need(len({r["round"] for r in rs}) == len(rs), "Round repeated")
        frequencies = Counter(x["position"] for x in rs)
        need(
            len(frequencies) == len(p["arms"]) and len(set(frequencies.values())) == 1,
            "Position unbalanced",
        )
        need(len({r["image_sha256"] for r in rs}) == 1, "Rebuild changed image")
        need(all(r["proof_from"] == rs[0]["slot"] for r in rs), "Proof slot mismatch")
    need(len(t["summary"]) == len(runs), "Summary length")
    summaries = groups(t["summary"], "case", "arm")
    checked = 0
    for key, rs in runs.items():
        s = one(summaries, *key)
        need(int(s["accepted"]) == len(rs) and int(s["distinct_images"]) == 1, "Group QA")
        for k, v in s.items():
            if k.startswith("median_") and v != "":
                equal(v, median(float(r[k[7:]]) for r in rs), k)
                checked += 1
    actual_slots = {r["slot"] for r in t["runs"]}
    need(len(actual_slots) == len(t["runs"]), "Duplicate slot")
    for table in ("calls", "processes", "pages"):
        need({row["slot"] for row in t[table]} == actual_slots, "Orphaned slot")
    allowed = set()
    for job in t["runs"]:
        for phase in ("build", "scan", "jump", "view", "pages", "cert"):
            allowed.add((job["slot"], phase))
        if job["arm"] in ("A", "B"):
            allowed.add((job["slot"], "probe"))
    need(set(groups(t["processes"], "slot", "phase")) == allowed, "Unexpected processes")
    expected = {
        (z["slot"], z["phase"]) for z in t["processes"] if z["phase"] != "build" and z["status"] == "ok"
    }
    need(set(groups(t["calls"], "slot", "phase")) == expected, "Unexpected calls")
    return checked


def check_slot(r, p, procs, calls, pages):
    k = r["slot"]
    native = r["arm"] in ("A", "B")
    c = p["cases"][r["case"]]
    n = c["rows"]
    need(int(r["rows"]) == n and int(r["bindings"]) == c["count"], "Source/cardinality")
    need(int(r["matched_centers"]) == c["centers"], "Center mismatch")
    need(int(r["certificate_bytes"]) == c["certificate"]["bytes"], "Certificate")
    total = int(r["total_ns"])
    need(0 < total <= int(r["build_wall_ns"]), "Build clocks")
    equal(r["first_open_ns"], one(procs, k, "scan")["open_ns"], "First open")
    for metric in ("max_rss_bytes", "temporary_peak_sampled_bytes"):
        measured = max(
            int(one(procs, k, phase)[metric])
            for phase in ("build", "scan", "jump", "view", "pages", *(["probe"] if native else []))
        )
        equal(measured, r[metric], "Peak metric")
    equal(r["ingest_rows_s"], n * 1e9 / total, "ingestion")
    equal(r["bytes_per_triple"], int(r["bytes"]) / n, "image bytes/triple")
    parts = sum(int(r[x]) for x in ("read_ns", "construct_ns", "write_sync_ns"))
    need(parts <= total and (native or parts == total), "Phase totals")
    # Count bytes on disk before the adapter envelope. TLRECT02 has no adapter.
    r["index_bpt"] = (int(r["bytes"]) - (96 if native else 0)) / n
    if native:
        orders = ("SPO", "SOP", "PSO", "POS", "OSP", "OPS")
        count = 4 if r["arm"] == "A" else 6
        need(int(r["envelope_bytes"]) == 96 and int(r["physical_orders"]) == count, "V5 envelope")
        need(
            sum(int(r[o + "_bytes"]) for o in orders) == int(r["v5_bytes"]) == int(r["bytes"]) - 96,
            "V5 physical bytes",
        )
        need(
            sum(int(r[x]) for x in ("payload", "replicas", "navigation", "headers"))
            == int(r["v5_bytes"]),
            "V5 accounting",
        )
        equal(r["index_bpt"], r["v5_bytes_per_triple"], "V5 component total")
    else:
        need(
            sum(int(r[x]) for x in ("navigation", "incidence", "headers")) == int(r["bytes"]),
            "Rectangle accounting",
        )
    modes = ["scan", "jump", "view"] + (["probe"] if native else [])
    for phase in ("build", *modes, "pages", "cert"):
        proc = one(procs, k, phase)
        if phase == "cert" and r["proof_from"] != k:
            need(proc["status"] == "pinned_reuse" and not calls[k, phase], "Proof reuse")
            continue
        need(proc["status"] == "ok" and int(proc["exit_code"]) == 0, "Process")
        if phase == "build":
            equal(proc["wall_ns"], r["build_wall_ns"], "Build wall")
            equal(proc["max_rss_bytes"], r["builder_peak_rss"], "Build RSS")
            equal(proc["temporary_peak_sampled_bytes"], r["builder_temp_sampled"], "Build scratch")
            continue
        cs = calls[k, phase]
        expected = 4 if phase in modes else 1
        need(len(cs) == expected, "Call count")
        for i, z in enumerate(cs):
            need(z["process_status"] == "ok" and int(z["trial"]) == i, "Invocation")
            need(z["strategy"] == (phase if expected == 4 else "view"), "Unexpected mode")
            need(
                [int(z[j]) for j in ("answer", "centers", "largest")]
                == [c[j] for j in ("count", "centers", "largest")],
                "Scalar mismatch",
            )
            need(z["open_ns"] == proc["open_ns"], "Open time")
        if phase == "cert":
            continue
        equal(proc["max_rss_bytes"], r[phase + "_peak_rss"], "Phase RSS")
        equal(proc["temporary_peak_sampled_bytes"], r[phase + "_temp_sampled"], "Phase scratch")
        if phase == "view":
            equal(cs[0]["used"], r["view_used"], "View bytes")
            equal(cs[0]["allocated"], r["view_allocated"], "View capacity")
            need(int(r["view_used"]) == c["centers"] * (24 if native else 40), "Block width")
        times = [int(x["total_ns"]) for x in cs]
        clock = int(proc["open_ns"])
        if phase in modes:
            equal(times[0], r[phase + "_first_ns"], "First call")
            equal(median(times[1:]), r[phase + "_repeat_ns"], "Median repeat")
            equal(clock + times[0], r[phase + "_open_plus_first_ns"], "First with open")
            for i in range(1, 5):
                # Cumulative in-engine time measured in this process. No extrapolation.
                r[f"{phase}_cumulative_{i}_ns"] = clock + sum(times[:i])
            r[phase + "_process_ns"] = int(proc["wall_ns"])
        elif phase == "pages":
            equal(clock, r["pages_open_ns"], "Pages open")
            equal(times[0], r["pages_view_ns"], "Pages view")
            r["pages_process_ns"] = int(proc["wall_ns"])
            obs = pages[k,]
            need(len(obs) == len(c["offsets"]) == 7, "Page requests")
            for i, (off, point) in enumerate(zip(c["offsets"], obs, strict=True)):
                need(point["process_status"] == "ok" and int(point["index"]) == i, "Page index")
                need(int(point["offset"]) == off and int(point["limit"]) == p["width"], "Offset")
                count = min(p["width"], max(0, c["count"] - off))
                need(int(point["rows"]) == count and count * 24 == c["pages"][i]["bytes"], "Width")
                need(
                    int(point["open_ns"]) == clock and int(point["build_view_ns"]) == times[0],
                    "Page start",
                )
            sum_ns = sum(int(x["ns"]) for x in obs)
            r["page_scratch_max"] = max(int(x["scratch"]) for x in obs)
            r["view_and_seven_ns"] = times[0] + sum_ns
            equal(sum_ns, r["pages_seven_ns"], "Seven kernels")
            equal(clock + times[0] + sum_ns, r["pages_open_view_seven_ns"], "Page pipeline")
            equal(obs[0]["ns"], r["page_first_ns"], "First page")
            equal(obs[4]["ns"], r["page_tail_ns"], "Tail page")
            equal(clock + times[0] + int(obs[0]["ns"]), r["pages_open_view_first_ns"], "First pipeline")
            equal(obs[3]["ns"], r["page_middle_ns"], "Halfway call")
    counts = [m for m in modes if m != "view"]
    for col in (
        "first",
        "repeat",
        "process",
        "open_plus_first",
        *(f"cumulative_{i}" for i in range(1, 5)),
    ):
        r[f"best_count_{col}_ns"] = min(int(r[f"{m}_{col}_ns"]) for m in counts)


def check_existing(t):
    by_slot = groups(t["runs"], "slot")
    checked = 0
    planned = Counter(
        (r["slot"], ref) for r in t["runs"] if r["arm"] not in ("A", "B") for ref in ("A", "B")
    )
    observed = Counter((x["slot"], x["control"]) for x in t["contrasts"])
    need(planned == observed, "Missing or duplicate contrast")
    for c in t["contrasts"]:
        r = one(by_slot, c["slot"])
        b = one(by_slot, c["control_slot"])
        need(r["block"] == b["block"] and b["arm"] == c["control"], "Unpaired contrast")
        for k, val in c.items():
            if k.endswith("_ratio") and val != "":
                metric = k[:-6]
                if metric.startswith("best_count"):
                    metric += "_ns"
                equal(val, float(r[metric]) / float(b[metric]), k)
                checked += 1
    return checked


METRICS = """
    bytes_per_triple index_bpt ingest_rows_s total_ns build_wall_ns builder_peak_rss builder_temp_sampled
    first_open_ns scan_first_ns scan_repeat_ns jump_repeat_ns view_repeat_ns best_count_repeat_ns
    best_count_first_ns best_count_open_plus_first_ns scan_cumulative_1_ns scan_cumulative_2_ns
    scan_cumulative_3_ns scan_cumulative_4_ns best_count_cumulative_1_ns best_count_cumulative_2_ns
    best_count_cumulative_3_ns best_count_cumulative_4_ns scan_process_ns best_count_process_ns
    view_used view_allocated page_scratch_max pages_peak_rss scan_peak_rss page_first_ns
    page_middle_ns page_tail_ns pages_seven_ns view_and_seven_ns pages_open_ns
    pages_open_view_first_ns pages_open_view_seven_ns pages_process_ns
""".split()


def contrasts(p, t):
    slots = groups(t["runs"], "case", "round", "arm")
    for key, trial in sorted(groups(t["runs"], "case", "arm").items()):
        case, arm = key
        bases = ["A", "B"] if arm not in ("A", "B") else (["B"] if arm == "A" else [])
        if arm == "dual-stars-auto":
            bases += [x for x in ("dual-stars-plain", "forward-auto") if x in p["arms"]]
        for base in bases:
            control = [one(slots, case, r["round"], base) for r in trial]
            for metric in METRICS:
                x = [float(r[metric]) for r in trial]
                y = [float(r[metric]) for r in control]
                yield dict(
                    case=case,
                    treatment=arm,
                    reference=base,
                    metric=metric,
                    **stats(x, y, higher=metric == "ingest_rows_s"),
                )
