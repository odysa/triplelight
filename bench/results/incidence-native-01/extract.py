"""Emit append-only extracts. Summaries use independently rebuilt, accepted slots."""
from collections import Counter, defaultdict
import csv
from pathlib import Path
from statistics import median
from tempfile import mkdtemp

from reference import identity, read, save
from receipt import MODES

FIELDS = ("seq", "round", "block", "position", "case", "arm", "slot")
PROC = ("status", "execution_status", "exit_code", "reason", "warm_input_ns", "open_ns",
        "wall_ns", "user_s", "system_s", "max_rss_bytes", "temporary_peak_sampled_bytes",
        "temporary_samples", "minor_faults", "major_faults", "in_blocks", "out_blocks",
        "free_before")


def write(path, rows):
    header = list(dict.fromkeys([*FIELDS, *(k for row in rows for k in row)]))
    with path.open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


def slot_rows(root, job, case, tables):
    folder = root/job["slot"]
    rec = folder/"report.json"
    state = read(rec) if rec.is_file() else {}
    fallback = "interrupted" if folder.exists() else "pending"
    run = {**job, "status": state.get("status", fallback), "errors": " | ".join(state.get("errors", [])),
           "rows": case["rows"], "bindings": case["count"], "flat_answer_bytes": case["count"]*24,
           "certificate_bytes": case["certificate"]["bytes"], "matched_centers": case["centers"],
           "leaf_entries": case["entries"], "proof_from": state.get("proof_from"),
           "image_sha256": (state.get("image") or {}).get("sha256")}
    processes = []
    discrepancies = []
    for stage in ("build", *MODES, "pages", "probe", "cert", "verify", "SPO", "SOP", "PSO", "POS", "OSP", "OPS"):
        sub = folder/stage
        verdict = state.get("stages", {}).get(stage)
        if not sub.exists() and not verdict:
            continue
        result = read(sub/"result.json") if (sub/"result.json").exists() else {}
        if result.get("status") != verdict and verdict not in ("pinned_reuse", "not_run"):
            discrepancies.append(stage + " receipt")
        for log in ("stdout", "stderr"):
            file = sub/log
            if log in result and (not file.exists() or identity(file) != result[log]):
                discrepancies.append(stage + " " + log)
        entry = {**job, "phase": stage, **{k: result.get(k) for k in PROC}}
        entry["status"] = entry["status"] or verdict or "interrupted"
        processes.append(entry)
        tables["processes"].append(entry)
        if stage == "build":
            run.update(result.get("storage", {}))
            run["builder_peak_rss"] = result.get("max_rss_bytes")
            run["builder_temp_sampled"] = result.get("temporary_peak_sampled_bytes")
            run["build_wall_ns"] = result.get("wall_ns")
        if stage == "scan":
            run["first_open_ns"] = result.get("open_ns")
        parsed = result.get("records", [])
        view_ns = None
        for row in parsed:
            if not isinstance(row, dict):
                continue
            if row.get("stage") == "pair":
                tables["calls"].append({**job, "phase": stage, "process_status": entry["status"],
                                       "open_ns": entry["open_ns"], **row})
                if stage == "pages":
                    view_ns = row.get("total_ns")
            if row.get("stage") == "page":
                tables["pages"].append({**job, "process_status": entry["status"],
                    "open_ns": entry["open_ns"], "build_view_ns": view_ns, **row})
        if result.get("status") != "ok":
            continue
        if stage in (*MODES, "probe"):
            obs = [r for r in parsed if r["stage"] == "pair"]
            run[stage+"_first_ns"] = obs[0]["total_ns"]
            run[stage+"_repeat_ns"] = median(r["total_ns"] for r in obs[1:])
            run[stage+"_open_plus_first_ns"] = result["open_ns"] + obs[0]["total_ns"]
            run[stage+"_peak_rss"] = result["max_rss_bytes"]
            run[stage+"_temp_sampled"] = result["temporary_peak_sampled_bytes"]
            if stage == "view":
                run["view_used"] = obs[0]["used"]
                run["view_allocated"] = obs[0]["allocated"]
        elif stage == "pages":
            pages = [r for r in parsed if r["stage"] == "page"]
            run["pages_open_ns"] = result["open_ns"]
            run["pages_view_ns"] = view_ns
            run["page_first_ns"] = pages[0]["ns"]
            run["page_middle_ns"] = pages[3]["ns"]
            run["page_tail_ns"] = pages[4]["ns"]
            run["pages_seven_ns"] = sum(r["ns"] for r in pages)
            run["pages_open_view_first_ns"] = result["open_ns"] + view_ns + pages[0]["ns"]
            run["pages_open_view_seven_ns"] = result["open_ns"] + view_ns + run["pages_seven_ns"]
            run["pages_peak_rss"] = result["max_rss_bytes"]
            run["pages_temp_sampled"] = result["temporary_peak_sampled_bytes"]
            for i, digest in enumerate(result["pages"]):
                file = sub/f"{i}.le"
                if not file.is_file() or identity(file) != digest or digest != case["pages"][i]:
                    discrepancies.append(f"page {i}")
    if discrepancies:
        run["status"] = "invalid_evidence"
        run["errors"] += " | " + " | ".join(discrepancies)
    service = [r for r in processes if r["phase"] in ("build", *MODES, "pages", "probe")]
    for metric in ("max_rss_bytes", "temporary_peak_sampled_bytes"):
        run[metric] = max((r[metric] for r in service if r.get(metric) is not None), default=None)
    tables["runs"].append(run)


def summarize(runs):
    groups = defaultdict(list)
    matched = {}
    for run in runs:
        groups[run["case"], run["arm"]].append(run)
        if run["status"] == "ok":
            matched[run["case"], run["round"], run["arm"]] = run
    aggregate = []
    ratios = []
    for (key, arm), jobs in groups.items():
        done = [r for r in jobs if r["status"] == "ok"]
        row = {"case": key, "arm": arm, "planned": len(jobs), "accepted": len(done),
               "pending": sum(j["status"] == "pending" for j in jobs)}
        row["failed"] = row["planned"]-row["accepted"]-row["pending"]
        row["distinct_images"] = len({r["image_sha256"] for r in done})
        for field in dict.fromkeys(f for j in done for f in j):
            if field in FIELDS:
                continue
            values = [j[field] for j in done if type(j.get(field)) in (int, float)]
            if values:
                row["median_"+field] = median(values)
        aggregate.append(row)
        if arm in ("A", "B"):
            continue
        for r in done:
            for base in ("A", "B"):
                control = matched.get((key, r["round"], base))
                if not control:
                    continue
                pair = {**{k: r[k] for k in FIELDS}, "control": base, "control_slot": control["slot"]}
                for field in ("bytes_per_triple", "ingest_rows_s", "total_ns", "max_rss_bytes",
                              "temporary_peak_sampled_bytes", "first_open_ns", "scan_first_ns",
                              "scan_repeat_ns", "jump_first_ns", "jump_repeat_ns", "view_first_ns",
                              "view_repeat_ns", "view_used", "pages_open_view_first_ns",
                              "pages_open_view_seven_ns", "pages_seven_ns"):
                    if control.get(field) and r.get(field) is not None:
                        pair[field+"_ratio"] = r[field]/control[field]
                for state in ("first", "repeat"):
                    baseline = min(control[f"{m}_{state}_ns"] for m in ("scan", "jump", "probe"))
                    factor = min(r[f"{m}_{state}_ns"] for m in ("scan", "jump"))
                    if baseline:
                        pair[f"best_count_{state}_ratio"] = factor/baseline
                ratios.append(pair)
    return aggregate, ratios


def report(root, p):
    out = Path(mkdtemp(dir=root, prefix="extract-"))
    tables = {k: [] for k in ("runs", "processes", "calls", "pages")}
    for job in p["jobs"]:
        slot_rows(root, job, p["cases"][job["case"]], tables)
    tables["summary"], tables["contrasts"] = summarize(tables["runs"])
    for name, rows in tables.items():
        write(out/(name+".csv"), rows)
    status = Counter(row["status"] for row in tables["runs"])
    complete = status["ok"] == len(p["jobs"])
    save(out/"qa.json", {"plan": identity(root/"plan.json"), "complete": complete,
                         "statuses": status, "rows": {k: len(v) for k, v in tables.items()}})
    print(out, dict(status), flush=True)
    return int(not complete)
