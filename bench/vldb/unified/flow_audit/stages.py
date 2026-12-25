"""Keep launch admission distinct from measured execution and reconstruction."""

from math import isclose

from .capture import data, require, unique

FAILURE = "failed ValueError page cache unverified"
REFUSED = {"1-A-warm", "2-A-warm"}


def admission(phase, raw, sizes, page, report):
    name = phase["name"]
    prefix = f"result/{name}/"
    status = FAILURE if name in REFUSED else "ok"
    require(data(raw[prefix + "verdict.json"]) == {"status": status}, "verdict")
    start = data(raw[prefix + "cache.json"])
    require(phase["state"] == start["state"], "cache mode")
    require(
        [f["file"] for f in start["pages"]] == phase["cache_files"], "checked files"
    )
    pages = 0
    mismatches = {}
    for item in start["pages"]:
        key = item["file"]
        n = (sizes[key] + page - 1) // page
        present = item["resident"]
        require(item["pages"] == n and 0 <= present <= n, "page counts")
        pages += n
        unready = n - present if phase["state"] == "warm" else present
        if unready:
            mismatches[key] = unready
    require(start["verified"] is (not mismatches), "cache classification")
    require(bool(mismatches) == (name in REFUSED), "admission")
    if mismatches:
        actual = {k.removeprefix(prefix) for k in raw if k.startswith(prefix)}
        require(actual == {"cache.json", "verdict.json"}, "work after refusal")
        require(report == {"failure": FAILURE}, "imputed failure")
    return dict(
        status=status,
        checked=pages,
        unready=mismatches,
        preparation_ns=start["preparation_ns"],
    )


def metrics(phase, raw, spec, report, feeds):
    prefix = f"result/{phase['name']}/"
    usage = data(raw[prefix + "resources.json"])
    for field in ("wall_ns", "temporary_peak_sampled_bytes"):
        require(usage[field] == report[field], field)
    require(
        usage["status"] == "ok" and 0 < usage["wall_ns"] <= phase["deadline"] * 10**9,
        "phase budget",
    )
    orders = phase["orders"]
    if not orders:
        require(usage["exit_code"] == 0 and usage["temporary_samples"] > 0, "batch")
        require(usage["max_rss_bytes"] == report["process_rss_bytes"], "process RSS")
        return usage
    processes = usage["processes"]
    require(set(processes) == {"worker", *orders}, "pipeline")
    require(all(p["exit_code"] == 0 for p in processes.values()), "process failed")
    require(usage["free_low_bytes"] >= spec["reserve"], "disk reserve")
    require(usage["sample_interval_s"] == 0.02 and usage["samples"] > 0, "sampler")
    require(usage["rss_sampled_bytes"] <= spec["sampled_rss"], "resident limit")
    rss = [p["max_rss_bytes"] for p in processes.values()]
    require(usage["rss_sum_of_maxima"] == sum(rss), "RSS sum")
    require(usage["rss_largest_process"] == max(rss), "RSS maximum")
    for field in ("rss_sampled_bytes", "rss_sum_of_maxima", "rss_largest_process"):
        require(usage[field] == report[field], field)
    cpu = sum(p["system_s"] + p["user_s"] for p in processes.values())
    require(isclose(cpu, report["cpu_s"], rel_tol=1e-12), "CPU")
    require(
        isclose(
            len(orders) * spec["rows"] * 1e9 / usage["wall_ns"],
            report["native_input_rows_per_s"],
            rel_tol=1e-12,
        ),
        "feed rate",
    )
    for order in orders:
        feed = data(raw[prefix + order + ".log"])
        require(
            feed
            == dict(
                schema="native-feed-v1",
                order=order,
                encoding="u64le[3]",
                sample=0,
                sample_sha256=None,
                rows=spec["rows"],
                sha256=feeds[order],
            ),
            "feed",
        )
    return usage


def counters(phase, body, n, size):
    if phase["arm"] == "F":
        tokens = [x.split("=") for x in body.decode().split()]
        c = unique([(k, int(v)) for k, v in tokens])
        if phase["action"] == "build":
            require(
                c["source"] == c["pos_source"] == n and c["spill"] == 0, "grammar build"
            )
        else:
            require(c["verified"] == c["walk"] == c["complete"] == 1, "cycle walk")
            require(
                c["distinct"] == n and c["input_bytes"] == size, "grammar verification"
            )
    else:
        c = data(body)
        require(c["mode"] == phase["action"] and c["width"] == 256, "tile mode")
        if c["mode"] != "build":
            require(c["directory"] + c["images"] == size == c["bytes"], "tile image")
            require(
                c["decoded"] == n and c["reopened"] == c["repeated_bytes"] == 0,
                "tile pass",
            )
    require(c["rows"] == n, "worker rows")
    if phase["action"] == "build":
        parts = sum(c[k] for k in ("payload", "navigation", "replicas", "framing"))
        require(parts == size == c["bytes"], "build accounting")
    return c


def storage(report, base):
    out = {}
    for arm in "AEF":
        image = base["index"] if arm == "A" else report["images"][arm]["bytes"]
        proxy = image + base["metadata"] + base["dictionary"]
        out[arm] = dict(
            index=image,
            with_terms=proxy,
            index_saved=base["index"] - image,
            total_saved=base["total"] - proxy,
            index_bpt=round(image / base["rows"], 9),
            with_terms_bpt=round(proxy / base["rows"], 9),
            index_saved_ppm=round(1e6 * (1 - image / base["index"])),
            total_saved_ppm=round(1e6 * (1 - proxy / base["total"])),
        )
        if arm != "A":
            build = report["attempts"][arm + "-build"]
            require(build["index_bpt"] == image / base["rows"], "index ratio")
            require(
                build["with_native_dictionary_bpt"] == proxy / base["rows"], "proxy"
            )
            require(build["fraction_original"] == proxy / base["total"], "space ratio")
    return dict(
        rows=base["rows"],
        dictionary=base["dictionary"],
        manifest=base["metadata"],
        images=out,
    )
