"""Replay the failed startup and its accounting without running any queries."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SEAL = "7ce2a79b840169a716e3a3dcc1803e8ea681a6dc5508db04b1d5915b4b5d997b"
COHORTS = ("mini", "counts")
APIS = ("embedded", "http")
PHASES = ("cold", "reopen")
PASSES = ("fresh", "repeat")
ORDERS = ("SOR", "ROS", "OSR", "RSO", "ORS", "SRO")
LEADS = ("embedded", "http", "http", "embedded", "embedded", "http")
FILES = ("MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp")
GIB = 1 << 30


def require(test, why):
    if not test:
        raise ValueError(why)


def authenticated(path, expected):
    require(path.is_file() and not path.is_symlink(), "missing receipt " + path.name)
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "digest mismatch " + path.name)
    return raw


def tabular(raw):
    stream = csv.DictReader(StringIO(raw.decode("ascii")), delimiter="\t", strict=True)
    result = list(stream)
    require(len(set(stream.fieldnames)) == len(stream.fieldnames), "duplicate field")
    require(all(None not in row and None not in row.values() for row in result), "short or long row")
    return result


def load(directory=ROOT / "receipts"):
    roster = authenticated(directory / "SHA256SUMS", SEAL)
    result, names = {}, {"SHA256SUMS"}
    for line in roster.decode("ascii").splitlines():
        h, name = line.split("  ", 1)
        raw = authenticated(directory / name, h)
        result[Path(name).stem] = json.loads(raw) if name.endswith(".json") else tabular(raw)
        names.add(name)
    require(names == {p.name for p in directory.iterdir()} and len(result) == 9, "receipt inventory")
    return result


def check_prior(data, prior):
    """Optional cross-check against the separately published import and build inventories."""
    hashes = data["study"]["prior_files"]
    def member(name):
        return authenticated(prior / name, hashes[name])
    inventory = tabular(member("billion/files.tsv"))
    context = json.loads(member("revision5/receipts/context.json"))
    report = json.loads(member("billion/receipts/run.json"))
    require(context["binaries"] == data["study"]["binaries"], "prior executable hashes")
    require(report["archive_sha256"] != data["study"]["archive_sha256"], "separate trials")
    files = {(d["image"], d["member"]): d for d in data["residency"]}
    for entry, image in product(inventory, ("stock", "compact")):
        row = files[image, entry["file"]]
        require(row["bytes"] == entry[image + "_B"] and row["file_sha256"] == entry[image + "_sha256"],
                "prior image inventory")
    require(len(files) == len(inventory) * 2 == 12, "incomplete image inventory")


def check_enrollment(study):
    require(study["registered"] == list(COHORTS), "registered cohorts")
    require(study["apis"] == list(APIS) and study["phases"] == list(PHASES)
            and study["passes"] == list(PASSES), "design axes")
    require(study["graph"] == "derived-55-v1" and study["triples"] == 1253567798, "graph")
    require(study["boot_consistent"] is True and study["cpus"] == 8, "host checks")
    require(study["controls"] == dict(cache_mib=1024, threads=4, http_limit_mib=32,
                                      ready_timeout=320, request_timeout=60, worker_timeout=900), "limits")
    require(study["cap_B"] == 5 * GIB and study["headroom_B"] == 2 * GIB, "campaign ceiling")
    sets = study["cohorts"]
    require(set(sets) == {"all", "natural", *COHORTS}, "cohort ledger")
    shape = {"all": (2658, 1394, 1), "natural": (482, 422, 0), "mini": (36, 32, 0),
             "counts": (280, 168, 0)}
    amounts = {"mini": 17258, "counts": 280, "natural": 2237276}
    for name, cohort in sets.items():
        n = cohort["queries"]
        require((n, cohort["with_mandatory"], cohort["with_optional_only"]) == shape[name], "membership")
        require(n == sum(cohort["categories"].values()), "source category census")
        require(0 <= cohort["jena_original"] <= cohort["v3_original"] <= n, "historical coverage")
        if name == "all":
            require("forecast" not in cohort, "corpus counted in trial")
            continue
        forecast = cohort["forecast"]
        phases = list(PHASES) if name in COHORTS else ["cold"]
        require(forecast["phases"] == phases and forecast["rows_per_pass"] == amounts[name],
                "planned responses")
        units = 6 * 3 * len(phases)
        workers = units * len(APIS)
        slots = workers * len(PASSES) * n
        require(forecast["processes"] == workers and forecast["scheduled"] == slots, "forecast jobs")
        require(forecast["bodies_B"] == workers * len(PASSES) * forecast["bytes_per_pass"],
                "body forecast")
        require(forecast["admin_B"] == units * (2**21 + n * 7680), "metadata allowance")
        require(forecast["rounding_B"] == (units * n + slots) * 4096, "file rounding")
        require(forecast["estimate_B"] == sum(forecast[f] for f in
                ("admin_B", "rounding_B", "bodies_B", "staged_B")), "retention forecast")
    require(sets["counts"]["categories"] == {"single_bgps": 280}, "count transformations")
    require(sets["natural"]["forecast"]["bodies_B"] > study["cap_B"], "excluded ledger")
    planned = sum(sets[s]["forecast"]["estimate_B"] for s in COHORTS)
    require(study["admin_B"] == 64 * 2**20 and planned + study["admin_B"] == study["estimate_B"]
            and study["estimate_B"] + study["headroom_B"] < study["cap_B"], "budget")


def check_attempts(attempts, service):
    require(len(attempts) == 4, "worker evidence")
    for i, ((api, phase), w) in enumerate(zip(product(APIS, PHASES), attempts, strict=True)):
        expected = ("1", "ready", "-9") if i == 0 else ("0", "preflight", "absent")
        require((w["api"], w["condition"]) == (api, phase), "worker order")
        require((w["launched"], w["stage"], w["wait_exit"]) == expected, "worker state")
        require(all(w[k] == "0" for k in ("ready", "active_request", "completed", "worker_timeout",
                                           "request_timeouts", "accepted")), "unexpected request or admission")
        require(w["fresh_skipped"] == w["repeat_skipped"] == "36", "skipped attempts")
    require(sum(int(w[p + "_skipped"]) for w in attempts for p in PASSES)
            == service["controller"]["planned"] == 288, "arm accounting")


def cells(data):
    """One row per scheduled pass, independent of private query text or reference values."""
    attempts = {(a["api"], a["condition"]): a for a in data["attempts"]}
    enrolled = data["study"]["cohorts"]
    for assignment in data["assignments"]:
        cohort = assignment["cohort"]
        arm = assignment["arm"]
        n = enrolled[cohort]["queries"]
        first = assignment["first_api"]
        order = APIS if first == "embedded" else APIS[::-1]
        for api, phase, sweep in product(order, PHASES, PASSES):
            evidence = attempts[api, phase] if assignment["entered"] == "1" else None
            skipped = int(evidence[sweep + "_skipped"]) if evidence else 0
            launched = int(evidence["launched"]) if evidence else 0
            yield dict(cohort=cohort, block=assignment["block"], position=assignment["position"],
                       arm=arm, api=api, startup=phase, sweep=sweep, scheduled=n,
                       in_launched_process=launched, skipped=skipped, blocked=0 if evidence else n)


def census(data):
    rows, audit = data["assignments"], data["audit"]
    require(len(rows) == 36, "assignment count")
    for i, row in enumerate(rows):
        section, offset = divmod(i, 18)
        b, pos = divmod(offset, 3)
        cohort = COHORTS[section]
        count = data["study"]["cohorts"][cohort]["queries"]
        require((row["cohort"], int(row["block"]), int(row["position"]), row["first_api"], row["arm"])
                == (cohort, b, pos + 1, LEADS[b], ORDERS[b][pos]), "assignment drift")
        require(int(row["queries"]) == count and int(row["scheduled"]) == count * 8, "slot count")
        require(row["entered"] == row["processes"] == ("1" if i == 0 else "0"), "launch after stop")
        require(row["qualified"] == "0" and row["status"] == ("skipped" if i == 0 else "blocked"),
                "wrong qualification")
    counts = {}
    for cohort in COHORTS:
        selected = [a for a in rows if a["cohort"] == cohort]
        passes = [r for r in cells(data) if r["cohort"] == cohort]
        submitted = sum(int(a["entered"]) for a in selected)
        statuses = Counter()
        for row in passes:
            for status in ("skipped", "blocked"):
                if row[status]:
                    statuses[status] += row[status]
        n = sum(r["scheduled"] for r in passes)
        require(n == statuses.total() == data["study"]["cohorts"][cohort]["forecast"]["scheduled"],
                "status total")
        counts[cohort] = dict(planned=n, planned_workers=len(passes) // len(PASSES),
                              observed_workers=sum(int(a["processes"]) for a in selected),
                              started=submitted, not_started=statuses["blocked"], statuses=dict(statuses),
                              worker_timeouts=0, nonzero_services=submitted, verified=0, verified_arms=0)
    require(audit["cohorts"] == counts, "audit mismatch")
    require(not audit["aggregate_valid"] and not audit["transport_valid"], "qualified failure")
    require(sum(c["planned"] for c in counts.values()) == data["study"]["slots"] == 45504,
            "registered calls")
    require((audit["campaign_incomplete"], audit["failed_qualification"], audit["blocked_no_directory"])
            == (1, 1, 35) and audit["total_errors"] == 37 and audit["failed_phase_checks"] == 2,
            "failure census")
    return counts


def check_group(data):
    samples = data["cgroup"]
    sequence = ["entry", "pre_eviction", "child_present", "after_wait"]
    require(set(samples) == set(sequence), "cgroup sample census")
    peak, usage = 0, 0
    counters = ("low", "high", "max", "oom", "oom_kill", "oom_group_kill")
    for step in sequence:
        s = samples[step]
        present = step == "child_present"
        require(s["child_present"] is present and s["controller_present"] is True
                and s["process_count"] == 1 + present, "cgroup membership")
        require(s["memory.max"] == 12 * GIB and s["memory.swap.max"] == 0
                and s["memory.oom.group"] == 0, "memory policy")
        require(0 < s["memory.current"] <= s["memory.peak"] <= s["memory.max"], "resident charge")
        require(peak <= s["memory.peak"] and usage < s["cpu.stat"]["usage_usec"], "counter sequence")
        peak, usage = s["memory.peak"], s["cpu.stat"]["usage_usec"]
        require(set(s["memory.events"]) == set(counters), "memory.events shape")
        if step != "after_wait":
            require(all(s["memory.events"][k] == 0 for k in counters), "pre-existing memory incident")
    live, after = samples["child_present"], samples["after_wait"]
    delta = {k: after["memory.events"][k] - live["memory.events"][k] for k in counters}
    require(peak == after["memory.max"] and delta["max"] > 0, "no evidence of limit pressure")
    require(delta["oom"] > 0 and delta["oom_kill"] == 1 and delta["oom_group_kill"] == 0,
            "no unique out-of-memory kill")
    require(delta == dict(low=0, high=0, max=702, oom=3, oom_kill=1, oom_group_kill=0),
            "event count drift")
    child = data["service"]["child"]
    require(0 < child["peak_rss_bytes"] == 1024 * child["peak_rss_kib"] <= peak, "RSS units")
    require(child["exit"] == -9 and child["raw_wait_status"] == 9, "child exit")
    require(child["signals_sent"] == ["SIGTERM"], "cleanup signal")
    require(child["stage"] == "ready" and not child["active_request"]
            and child["completed"] == child["stdout_bytes"] == child["stderr_bytes"] == 0
            and not child["timeout"], "startup only")
    return delta


def check_service(data):
    service = data["service"]
    controller = service["controller"]
    require(controller["received"] == [15] and controller["supervisor_signals"] == []
            and controller["supervisor_stop"] is None, "controller outcome")
    require(controller["completed"] == 0 and controller["service_exit"] == controller["supervisor_exit"]
            == controller["audit_exit"] == 1, "status codes")
    require(service["engine"] == dict(access="owned", api="embedded", binary="clean_embedded", mode="stock",
                                     cache_mib=1024, threads=4, experimental_flags=[], phase="cold",
                                     staged_queries=36, executable_metadata_matched=True,
                                     statistics_required=True), "first engine")
    require(service["protection"] == dict(abi=4, canary=True, inherited=True, idle_events=0,
                                         mode="landlock-write-v1", no_new_privs=1,
                                         prelaunch_events=0, protected_files=12, supervisor_matches=0),
            "protection evidence")
    require(service["guard"] == dict(page_size=4096, eviction_rounds=1, stats_saved=None,
                                    post_interrupted=True, post_residency=None,
                                    accepted_transport=False, access_ok=False), "postcheck state")
    order = ("supervisor_start service_dispatch protected_start initial_begin initial_end eviction_begin "
             "readback_begin readback_end prelaunch_begin prelaunch_end spawn_begin child_observed "
             "child_reaped observer_return protected_end receipt_end supervisor_end").split()
    points = data["chronology"]
    require([p["event"] for p in points] == order, "timeline stage")
    offsets = {p["event"]: int(p["offset_ns"]) for p in points}
    require(list(offsets.values()) == sorted(set(offsets.values())) and offsets["supervisor_start"] == 0,
            "timeline order")
    observed = offsets["child_reaped"] - offsets["spawn_begin"]
    require(observed == service["child"]["elapsed_ns"] < data["study"]["controls"]["ready_timeout"] * 10**9,
            "child interval")
    require(controller["protected_ns"] == offsets["protected_end"] - offsets["protected_start"],
            "protected interval")
    disk = service["disk"]
    require(disk["free_at_launch_B"] >= 13 * GIB and disk["minimum_sampled_free_B"] >= 8 * GIB,
            "filesystem headroom")
    for name in ("prior", "exit_sample", "final_sample"):
        record = disk[name]
        require(max(record["allocated_B"], record["logical_B"]) == record["used_B"]
                < data["study"]["cap_B"], "output snapshot")


def check_pages(data):
    snapshots = {}
    for r in data["residency"]:
        key = r["image"], r["member"]
        require(key not in snapshots, "duplicate file")
        n = int(r["bytes"])
        require(0 <= int(r["initial"]) <= int(r["pages"]) == (n + 4095) // 4096, "page geometry")
        require(r["readback"] == r["prelaunch"] == "0", "not observed cold")
        snapshots[key] = n
    require(set(snapshots) == set(product(("stock", "compact"), FILES)), "snapshot members")
    for name, size in (("stock", 26451598094), ("compact", 26066341192)):
        require(sum(snapshots[name, key] for key in FILES) == size, "logical image size")
    events = data["notifications"]
    expected = [(name, 32) for name in FILES] + [(name, 16) for name in (FILES[0], *FILES[:0:-1])]
    require(len(events) == 12, "file activity")
    for i, (record, (name, mask)) in enumerate(zip(events, expected, strict=True)):
        require(record == dict(sequence=str(i), image="stock", member=name, mask=str(mask)),
                "unexpected file notification")


def replay(data):
    check_enrollment(data["study"])
    check_attempts(data["attempts"], data["service"])
    totals = census(data)
    check_service(data)
    check_pages(data)
    events = check_group(data)
    control = data["service"]["controller"]
    child = data["service"]["child"]
    return dict(outcome="stock startup OOM before readiness", query_metrics=None,
                scheduled=sum(c["planned"] for c in totals.values()),
                skipped=sum(c["statuses"].get("skipped", 0) for c in totals.values()),
                blocked=sum(c["statuses"]["blocked"] for c in totals.values()),
                engine_processes=sum(c["observed_workers"] for c in totals.values()),
                requests_started=0, request_timeouts=0, verified_answers=0, cohorts=totals,
                memory_events_delta=events, cgroup_peak_bytes=data["cgroup"]["after_wait"]["memory.peak"],
                child_peak_rss_bytes=child["peak_rss_bytes"], launch_through_wait_ns=child["elapsed_ns"],
                protected_ns=control["protected_ns"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--prior", type=Path, help="Also compare with the slim-directories-01 release.")
    parser.add_argument("--by-cell", action="store_true", help="Print all planned pass counts as TSV.")
    args = parser.parse_args()
    data = load()
    result = replay(data)
    if args.prior:
        check_prior(data, args.prior)
    if args.by_cell:
        rows = list(cells(data))
        writer = csv.DictWriter(sys.stdout, list(rows[0]), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    else:
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
