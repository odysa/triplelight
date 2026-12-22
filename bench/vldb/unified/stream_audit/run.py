"""Reconcile the start, omitted payload identities and every child of the captured run."""

from datetime import datetime
import json
from math import isfinite

from .archive import TRACE, digest, require


N = 100_000_000
GRIDS = ("auto", "monge", "online", "rolling")
ARMS = ("pages", *GRIDS)
PAGE = 4096
LIMIT = 24 << 30
DEADLINE = 1_800
REFUSAL = 'Error: Custom { kind: Other, error: "SPO sweep declined" }\n'
SEED = 21_764


def text(raw):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate JSON field")
        return dict(pairs)

    return json.loads(raw, object_pairs_hook=unique)


def same(actual, expected, label):
    # Keep bool and integer, float and integer distinct in structured controls.
    require(
        json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True),
        label,
    )


def counters(row, keys):
    require(
        all(type(row[k]) is int and 0 <= row[k] < 2**64 for k in keys),
        "unsigned counters",
    )


def registration(files, primary):
    shared = {
        "available",
        "boot",
        "cpu",
        "drivers.sha256",
        "kernel",
        "protocol.json",
        "transfer.sha256",
    }
    require(all(files[k] == primary[k] for k in shared), "primary host or protocol")
    drivers = files["drivers.sha256"].encode()
    require(
        b"da0f52cc5ce1f7353d7f1825ae9f646ede001d4dc69b2d0ae2f8f0c67136cd6f  bench/vldb/unified/trial/field.py"
        in drivers.splitlines(),
        "different field protocol",
    )
    host = text(primary["result/host.json"])
    spec = text(files["protocol.json"])
    same(
        spec["files"]["drivers.sha256"],
        dict(bytes=len(drivers), sha256=digest(drivers)),
        "driver set",
    )
    feed = text(primary["result/feeds.json"])["spo"]["feed"]
    require(
        spec["name"] == "l4-scale-01"
        and spec["actions"] == ["scale", "journal", "extra"]
        and spec["address_space"] == LIMIT
        and spec["page_size"] == host["page"] == PAGE
        and host["arch"] == "x86_64"
        and host["online_cpus"] == 4
        and spec["boot"] == host["boot"] == files["boot"].strip()
        and spec["design"]["seed"] == SEED,
        "supplement conditions",
    )
    require(
        feed["order"] == "spo"
        and feed["encoding"] == "u64le[3]"
        and feed["sample"] == N
        and host["dump"] == dict(bytes=24 * N, sha256=feed["sample_sha256"]),
        "different projection",
    )
    pins = {
        "scan": "e3fb10a31ad8f49b02e28e2bc20e8ffab5a00be9",
        "tile": "c3f2c7695dc0356112540527e99b0a22976bf1c7",
    }
    tools = {}
    for tool, pin in pins.items():
        entry = "package/suite/" + tool
        require(spec["sources"][entry + "-revision"] == pin, "wrong constructor source")
        tools[tool] = spec["files"][entry]
    expected = dict(
        arms=list(ARMS),
        boot=host["boot"],
        source=host["dump"],
        rows=N,
        tools=tools,
        timeout=DEADLINE,
        point_timeout=2 * DEADLINE,
    )
    same(text(files["extra/design.json"]), expected, "design")
    require(len(files[TRACE]) == 128, "trace width")
    return expected


def inventory(index, files):
    omitted = set()
    images = {}
    for arm in ARMS:
        prefix = "extra/" + arm + "/"
        image = prefix + "image"
        scratch = prefix + "build/scratch/" + ("runs" if arm == "pages" else "spill")
        omitted.update((image, scratch))
        image_info = text(files[image + ".json"])
        counters(image_info, ["bytes"])
        require(image_info["bytes"] > 0, "empty image")
        same(index[image], dict(included=False, **image_info), "final image drift")
        if arm != "pages":
            same(
                index[scratch],
                dict(bytes=0, included=False, sha256=digest(b"")),
                "strip spill",
            )
        else:
            require(index[scratch]["bytes"] > 0, "missing runs")
        images[arm] = dict(image=image_info, scratch=index[scratch]["bytes"])
    require(
        omitted == {k for k, v in index.items() if not v["included"]}, "omitted files"
    )
    return images


def sequence(files):
    outcome = {name: "ok" for name in ("truth", *ARMS)}
    outcome["pages"] = "ok-point"
    same(text(files["extra/status.json"]), outcome, "outcomes")
    transcript = []
    for name, status in outcome.items():
        same(text(files[f"extra/{name}.json"]), dict(status=status), "arm result")
        transcript += [f"starting {name}", f"{name} {status}"]
    transcript.append("{'ok': 5, 'ok-point': 1}")
    require(
        files["extra.log"].splitlines() == transcript
        and files["extra.status"] == "0\n",
        "phase order",
    )
    yield "truth"
    yield from ("pages/build", "pages/smaller", "pages/point")
    for name in GRIDS:
        yield name + "/build"
        for j in range(6):
            yield f"{name}/disk-{j}"
        yield name + "/peek"


def cold(files, phase, images):
    record = text(files[f"extra/{phase}/cache.json"])
    if phase == "truth":
        same(record, dict(state="unknown"), "truth page scope")
        return 0
    name, action = phase.split("/")
    source = action == "build"
    size = 24 * N if source else images[name]["image"]["bytes"]
    pages = (size + PAGE - 1) // PAGE
    target = dict(file="rows.bin" if source else "image", pages=pages, resident=0)
    same(
        record,
        dict(state="cold", verified=True, pages=[target]),
        f"page residency {phase}",
    )
    return pages


def child(files, phase, images):
    failed = phase == "pages/smaller"
    pages = cold(files, phase, images)
    base = f"extra/{phase}/"
    p = text(files[base + "resources.json"])
    fields = "exit_code wall_ns max_rss_bytes minor_faults major_faults in_blocks out_blocks temporary_peak_sampled_bytes temporary_samples".split()
    counters(p, fields)
    require(set(p) == {*fields, "status", "user_s", "system_s"}, "resource fields")
    require(
        (p["status"], p["exit_code"]) == (("failed", 1) if failed else ("ok", 0)),
        "child status",
    )
    require(
        files[base + "stderr"] == (REFUSAL if failed else ""),
        "unexpected child diagnostic",
    )
    budget = 2 * DEADLINE if phase == "pages/point" else DEADLINE
    require(
        0 < p["wall_ns"] <= budget * 10**9 and 0 < p["max_rss_bytes"] <= LIMIT,
        "resource ceiling",
    )
    require(p["temporary_samples"] > 0, "missing resource evidence")
    if not phase.endswith("/peek"):
        require(p["in_blocks"] * 512 >= pages * PAGE, "missing file reads")
    for key in ("user_s", "system_s"):
        require(
            type(p[key]) in (float, int) and isfinite(p[key]) and p[key] >= 0,
            "CPU accounting",
        )
    peak = p["temporary_peak_sampled_bytes"]
    if phase == "pages/build":
        require(
            peak >= images["pages"]["scratch"] and peak % 512 == 0, "runs allocation"
        )
    else:
        require(peak == 0, "unaccounted sampled temporary bytes")
    return dict(**p, cold_pages=pages, budget_s=budget)


def replay(files, index, primary):
    design = registration(files, primary)
    images = inventory(index, files)
    jobs = {key: child(files, key, images) for key in sequence(files)}
    require(
        len(jobs) == 36 and sum(bool(p["cold_pages"]) for p in jobs.values()) == 35,
        "phase coverage",
    )

    def stamp(which):
        return datetime.strptime(files["extra." + which].strip(), "%Y-%m-%dT%H:%M:%SZ")

    span = int((stamp("end") - stamp("start")).total_seconds())
    billed = sum(p["wall_ns"] for p in jobs.values())
    require(0 < billed < (span + 1) * 10**9, "overlapping child clocks")
    start, end = [
        int(files[f"extra.{k}"].splitlines()[1].split()[3]) for k in ("before", "after")
    ]
    require(start >= 10 << 30 and end >= 0, "disk check")
    return dict(
        design=design,
        images=images,
        processes=jobs,
        child_wall_ns=billed,
        span_s=span,
        available_bytes=[start, end],
    )
