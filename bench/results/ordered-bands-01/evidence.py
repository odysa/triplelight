"""Offline checks of ordered responses, transport, counters and paired assignments."""

import csv
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
from typing import NamedTuple


ROOT = Path(__file__).resolve().parent
MEASUREMENTS = ROOT / "measurements"
MEASUREMENT_SEAL = "209759c7a670ab2641cd1b5d7dcf2080870ce227ea31152fba4ba167faf9408f"
PANEL_SEAL = "a53474523349db9b1b700b1715db48ae48680b09c717cd27d7bc2edde9c21254"
REPORT_SEAL = "6b044738f66bf1a210482928dba4e102ba2cda7dd24b15dbe8f49ef216c2ca25"
MODEL_SEAL = "bb803522641cce3defdb33f05d0c99946eda8c2abab35e996da2766bf14a7a11"
SOURCE = ROOT.parent / "ordered-groups-05" / "guarded" / "source"
APIS = ("ids", "http")
PRIOR_REQUESTS = "98651526aaa7921cf10e1669b81bf92f6e7d8afbc3efbf4591677fccfab5e762"
PRIOR_ANSWERS = "209b0aac1acd6d7975e12bf733aa197f8857aedd09a365533aa7c3a2b8186346"
ARMS = "TZBDS"
PRIMARY = ("strideok", "stridelate", "fringeok", "fringelate", "singleok", "tightwide")
SECONDARY = ("ridgeok", "ridgelate", "foldok", "foldlate", "denseok", "denselate")
CASES = PRIMARY + SECONDARY
BLOCKS = range(60)
PASSES = (0, 1)


def check(condition, *detail):
    if not condition:
        raise ValueError(" ".join(map(str, detail)))


def authenticate(path, expected):
    check(path.is_file() and not path.is_symlink(), "missing data", path.name)
    content = path.read_bytes()
    check(sha256(content).hexdigest() == expected, "file changed", path.name)
    return content


def table(stem, directory=MEASUREMENTS):
    with (directory / (stem + ".tsv")).open(encoding="ascii", newline="") as stream:
        rows = csv.DictReader(stream, delimiter="\t", strict=True)
        check(len(set(rows.fieldnames)) == len(rows.fieldnames), "header", stem)
        data = list(rows)
        check(all(None not in row and None not in row.values() for row in data), "table shape", stem)
        return data


def enrollment(source):
    roster = authenticate(MEASUREMENTS / "SHA256SUMS", MEASUREMENT_SEAL)
    for line in roster.decode("ascii").splitlines():
        digest, name = line.split("  ", 1)
        authenticate(MEASUREMENTS / name, digest)
    check({p.name for p in MEASUREMENTS.iterdir()} ==
          {"SHA256SUMS"} | {s.split("  ", 1)[1] for s in roster.decode("ascii").splitlines()},
          "measurement inventory")
    authenticate(MEASUREMENTS / "index.json", REPORT_SEAL)
    authenticate(MEASUREMENTS / "predictions.tsv", MODEL_SEAL)
    root = source / "data"
    manifest = json.loads(authenticate(root / "manifest.json", PANEL_SEAL))
    for stem in ("requests", "expected", "diagnostics", "timed"):
        authenticate(root / (stem + ".tsv"), manifest[stem + "_sha256"])
    expected = {r["name"]: r for r in table("expected", root)}
    geometry = {r["name"]: r for r in table("diagnostics", root)}
    check(len(expected) == len(geometry) == manifest["cases"] == 12, "case census")
    check(tuple(k for k in expected if expected[k]["timed"] == "1") == CASES, "timing subset")
    requests = (root / "requests.tsv").read_text(encoding="ascii").splitlines()
    check([r.split("\t")[0] for r in requests] == list(expected), "request order")
    check((root / "timed.tsv").read_text(encoding="ascii").splitlines() == requests,
          "timing text")
    prior_text = "\n".join(requests[6:]) + "\n"
    prior_digests = "".join(expected[k]["body_sha256"] + "\n" for k in SECONDARY)
    check(sha256(prior_text.encode("ascii")).hexdigest() == PRIOR_REQUESTS and
          sha256(prior_digests.encode("ascii")).hexdigest() == PRIOR_ANSWERS, "prior commitments")
    for key, r in expected.items():
        check(r["rows"] == geometry[key]["rows"] and r["sha256"] == r["body_sha256"],
              "answer reference", key)
        check(r["cohort"] == ("primary" if key in PRIMARY else "secondary"), "cohort")
    model = {r["case"]: r for r in table("predictions")}
    check(tuple(model) == CASES, "model coverage")
    check_geometry(expected, geometry)
    for key in expected:
        bind_model(expected[key], geometry[key], model[key])
    return expected, geometry


def check_geometry(refs, geometry):
    """Verify the enrolled limits, controls and all five order-changing exchanges."""
    for k, g in geometry.items():
        rows, hits, uniform, pushes, inner, outer, candidates = (
            int(g[field]) for field in ("rows", "matches", "weighted", "pushes",
                                        "inner", "outer", "candidates"))
        check(0 < uniform <= hits <= pushes <= rows <= 2**20, "logical row counts", k)
        check(outer * inner == candidates <= 2**19 and int(g["keys"]) == 4, "shape ceiling", k)
        check((uniform < hits) == (k in PRIMARY[:4]), "mixed-hit group", k)
        check((inner > 128) == (k == "tightwide"), "capacity control", k)
        crossed = k.endswith("late")
        check(int(g["strict_crossings"]) == int(crossed), "crossing", k)
        category = "capacity" if inner > 128 else "cross" if crossed else "admit"
        check(refs[k]["category"] == category, "case category", k)
        if not crossed:
            check(g["first_wrong"] == "-1", "projection control", k)
            continue
        ok = k.removesuffix("late") + "ok"
        a = geometry[ok]
        for field in ("bag_sha256", "matches", "rows", "candidates", "outer", "inner",
                      "weighted", "pushes"):
            check(a[field] == g[field], "unmatched pair", k, field)
        delta = int(g["unique_keys"]) - int(a["unique_keys"])
        check(delta == (2 if k == "fringelate" else 0), "complete-key change", k)
        check(int(g["first_wrong"]) >= 0 and refs[ok]["body_bytes"] == refs[k]["body_bytes"]
              and refs[ok]["body_sha256"] != refs[k]["body_sha256"], "late control", k)
    single = geometry["singleok"]
    check(single["singletons"] == single["matches"] == single["pushes"] == single["rows"],
          "singleton control")


def treatment(arm, category):
    if arm == "Z":
        return "guarded" if category == "admit" else "guarded-packed"
    if arm in "TS":
        return "weighted"
    method = {"B": "banded", "D": "binned"}[arm]
    return method + ("-packed" if category == "capacity" else "")


def bind_model(ref, geometry, model):
    """Join the prior weighted oracle to the independent band predictions."""
    key = ref["name"]
    check(key == model["case"] and ref["body_sha256"] == model["body_sha256"], "prediction identity")
    for field in ("rows", "matches", "encoded", "outer", "inner", "distinct"):
        check(model[field] == geometry[field], "prediction disagreement", key, field)
    capacity = int(geometry["inner"]) > 128
    ranks = int(geometry["distinct"]) ** 2
    slots = ranks if not capacity and ranks <= int(geometry["outer"]) else 0
    check((slots > 0) == (key in PRIMARY[:4]) and int(model["bins"]) == slots, "bin threshold", key)
    check(int(model["capacity"]) == int(capacity), "width threshold", key)
    check(int(model["direct"]) == 0 and (int(model["queued"]) > 0) == (not capacity),
          "tie coverage", key)
    check(0 <= int(model["peak_live"]) <= int(model["queued"]) <= int(ref["rows"]),
          "queued work", key)
    ref["model"] = model
    # The original workload's S copied an older packer. This experiment's S repeats T.
    ref["markers_S"] = ref["markers_T"]
    weight = json.loads(ref["markers_T"])
    for arm in "BD":
        method = treatment(arm, ref["category"])
        if capacity:
            target = weight[:-1] + [weight[-1].replace("GROUP253 weighted ", f"GROUP253 {method} ")]
        else:
            fields = ["rows", "matches", "encoded", "inner", "runs", "mixed"]
            if arm == "D":
                fields.append("bins")
            counters = " ".join(f"{k}={model[k]}" for k in fields)
            target = [weight[0], f"GROUP253 {method} {counters}"]
        ref["markers_" + arm] = json.dumps(target, separators=(",", ":"))


def layout(block):
    if block == -1:
        return APIS[0], ARMS, CASES
    check(block in BLOCKS, "invalid block")
    pair, reverse = divmod(block, 2)
    arm_shift, request_shift = pair % 5, pair % 6
    lead = APIS[(request_shift % 2) ^ (arm_shift in (2, 3))]
    order = "".join(ARMS[(j + arm_shift) % 5] for j in (0, 1, 4, 2, 3))
    if request_shift >= 3:
        order = order[::-1]
    row = (0, 1, 11, 2, 10, 3, 9, 4, 8, 5, 7, 6)
    keys = tuple(CASES[(j + request_shift) % 12] for j in row)
    return (lead, order[::-1], keys[::-1]) if reverse else (lead, order, keys)


def assignment():
    for block in range(-1, 60):
        lead, order, keys = layout(block)
        for api in APIS if lead == "ids" else APIS[::-1]:
            for position, arm in enumerate(order if api == "ids" else order[::-1]):
                yield block, lead, api, position, arm, keys


def markers(row):
    """Decode the counter dictionary to check every numeric field in order."""
    route = row["route"]
    numbers = row["bridge"].split(",")
    check(len(numbers) == 12 and all(n.isdigit() for n in numbers), "bridge shape")
    lines = ["BRIDGE190 Bits Few " + " ".join(numbers)]
    if row["packed"]:
        fields = "rows runs keys distinct varying passes".split()
        fields = zip(fields, row["packed"].split(","), strict=True)
        lines.append("ORDERED223 packed " + " ".join(f"{k}={v}" for k, v in fields))
    if row["group"]:
        fields = "rows matches encoded".split()
        if route == "weighted" or route.endswith("-packed"):
            fields += ["weighted", "pushes"]
        else:
            fields += ["inner", "runs", "mixed"]
            if route == "binned":
                fields.append("bins")
        fields = zip(fields, row["group"].split(","), strict=True)
        lines.append(f"GROUP253 {route} " + " ".join(f"{k}={v}" for k, v in fields))
    return lines


def observed_signature(row, ref, arm):
    target = treatment(arm, ref["category"])
    check(row["route"] == target, "wrong diagnostic route", arm, ref["name"])
    lines = markers(row)
    expected = json.loads(ref["markers_" + arm])
    check(len(expected) == len(lines) and all(re.fullmatch(pattern, line)
          for pattern, line in zip(expected, lines)), "marker mismatch", arm, ref["name"])
    return lines


def verify_counters(archive):
    """Distinguish a traced zero-bin comparison from an unattempted capacity case."""
    methods = Counter()
    differences = 0
    for key in CASES:
        producer = {archive.observed[api, s, arm, key]["bridge"]
                    for api, s, arm in product(APIS, PASSES, ARMS)}
        check(len(producer) == 1, "inconsistent producer", key)
        g = archive.geometry[key]
        common = ",".join(g[field] for field in ("rows", "matches", "encoded"))
        weight = common + "," + g["weighted"] + "," + g["pushes"]
        direct = common + "," + ",".join(g[field] for field in ("inner", "runs", "mixed"))
        for api, sweep in product(APIS, PASSES):
            m = {arm: archive.observed[api, sweep, arm, key] for arm in ARMS}
            check(m["T"]["group"] == m["S"]["group"] == weight, "weighted reconstruction", key)
            differences += m["T"]["packed"] != m["S"]["packed"]
            z = m["Z"]
            check(z["group"] == (direct if z["route"] == "guarded" else weight),
                  "guarded reconstruction", key)
            if key == "tightwide":
                check(m["D"]["group"] == m["B"]["group"] == weight, "capacity agreement")
                methods["capacity"] += 1
            else:
                prefix, count = m["D"]["group"].rsplit(",", 1)
                check(m["B"]["group"] == prefix, "band discrepancy", key)
                methods["scatter" if int(count) else "comparison"] += 1
    check(methods == Counter(scatter=16, comparison=28, capacity=4), "scatter census")
    check(all(archive.admission[k] == v for k, v in methods.items()), "trace totals")
    check(differences == archive.admission["sham_marker_differences"] == 0, "T/S marker drift")


def sample(row, receipt, ref, ordinal):
    api = row["api"]
    wire = (receipt["native_rows"], receipt["http"], receipt["media"])
    transport = (ref["rows"], "", "") if api == "ids" else ("", "200", "application/sparql-results+json")
    check(receipt["api"] == api and receipt["ok"] == "1" and wire == transport,
          "transport receipt", api, row["key"])
    check(receipt["sha256"] == ref["body_sha256"] and receipt["size"] == ref["body_bytes"],
          "ordered answer", api, row["key"])
    ns, drop = int(row["ns"]), int(row["drop_ns"])
    check(ns > 0 and drop >= 0 and (api == "ids" or drop == 0), "invalid duration")
    return dict(key=row["key"], ordinal=ordinal, ns=ns, drop_ns=drop, size=int(receipt["size"]),
                sha256=receipt["sha256"], ok=True, rows=int(wire[0]) if wire[0] else None,
                code=int(wire[1]) if wire[1] else None, media=wire[2] or None)


def indexed(items, name):
    check(all(r[name] == str(i) for i, r in enumerate(items)), "invalid reference order", name)
    return {r[name]: r for r in items}


class Archive(NamedTuple):
    refs: dict
    geometry: dict
    calls: dict
    sessions: dict
    observed: dict
    admission: dict


def check_session(entry, samples, trace):
    # The acquisition wrote compact JSON with one final LF per record.
    raw = "".join(json.dumps(r, separators=(",", ":"), sort_keys=True) + "\n" for r in samples)
    marker_lines = "".join(line + "\n" for line in trace)
    check(sha256(raw.encode("ascii")).hexdigest() == entry["samples_sha256"], "sample file digest")
    check(sha256(marker_lines.encode("ascii")).hexdigest() == entry["markers_sha256"],
          "marker digest")
    counts = len(samples), sum(x["ns"] for x in samples), sum(x["drop_ns"] for x in samples)
    check(counts == tuple(int(entry[k]) for k in ("calls", "query_ns", "drop_ns")), "session totals")
    check(entry["exit"] == ("0" if entry["api"] == "ids" else "-15"), "exit code")
    check(counts[1] + counts[2] <= int(entry["wall_ns"]) <= 90 * 10**9
          and int(entry["peak_bytes"]) > 0, "process bounds")
    for metric, time in (("serial_qps", "query_ns"), ("worker_qps", "wall_ns")):
        check(str(round(len(samples) * 1e9 / int(entry[time]), 2)) == entry[metric],
              "process throughput", metric)


def verify_records(refs, geometry, calls, sessions, receipts, counters, admission):
    receipts = indexed(receipts, "receipt")
    counters = indexed(counters, "marker")
    used_receipts, used_markers = set(), set()
    timed, processes, observed = {}, {}, {}
    calls = iter(calls)
    for (block, lead, api, rank, arm, keys), entry in zip(assignment(), sessions, strict=True):
        phase = "diagnostic" if block < 0 else "timed"
        place = phase, str(block), api, arm
        check(tuple(entry[k] for k in ("phase", "block", "api", "arm", "lead", "position"))
              == (*place, lead, str(rank)), "session assignment", *place)
        samples, trace = [], []
        for sweep, i in product(PASSES, range(len(keys))):
            key = keys[i]
            row = next(calls, None)
            check(row is not None and tuple(row[k] for k in (
                "phase", "block", "api", "arm", "sweep", "position", "key"))
                == (*place, str(sweep), str(i), key), "call assignment", *place, sweep, i)
            ref = refs[key]
            check(row["receipt"] in receipts, "receipt index")
            used_receipts.add(row["receipt"])
            samples.append(sample(row, receipts[row["receipt"]], ref, len(samples)))
            if block < 0:
                check(row["marker"] in counters, "marker index")
                used_markers.add(row["marker"])
                m = counters[row["marker"]]
                trace.extend(observed_signature(m, ref, arm))
                observed[api, sweep, arm, key] = m
            else:
                check(row["marker"] == "", "unexpected timing trace")
                timed[api, sweep, block, arm, key] = row
        check_session(entry, samples, trace)
        if block >= 0:
            processes[api, block, arm] = entry
    check(next(calls, None) is None and used_receipts == set(receipts) and used_markers == set(counters),
          "unused or extra records")
    check(len(timed) == 14400 and len(observed) == 240 and len(processes) == 600, "incomplete study")
    check(sum(int(refs[row["key"]]["rows"]) for row in timed.values()) == admission["timed_rows"]
          and sum(int(refs[row["key"]]["body_bytes"]) for row in timed.values())
          == admission["timed_body_bytes"], "response totals")
    archive = Archive(refs, geometry, timed, processes, observed, admission)
    verify_counters(archive)
    return archive


def check_history(cases):
    check(len(cases) == 353, "missing conformance cases")
    for i, case in enumerate(cases):
        check(case["ordinal"] == str(i), "history order")
    for config in ("base", "weighted", "guarded", "banded", "binned"):
        outcomes = Counter(row[config] for row in cases)
        failures = [(r["suite"], r["case"]) for r in cases if r[config] == "fail"]
        check(outcomes == {"pass": 352, "fail": 1},
              "historical outcomes", config)
        check(failures == [("cast", "cast-decimal")], "failure list", config)


def load(source=SOURCE):
    check_history(table("w3c"))
    refs, geometry = enrollment(source)
    admission = json.loads((MEASUREMENTS / "admission.json").read_bytes())
    check(admission["format"] == "ordered-bands-v1" and
          all(admission[k] is True for k in ("shared_boot", "shared_store", "shared_build",
                                             "complete_graph_export")), "admission")
    check(all(admission[k] == 0 for k in ("dispatch_failures", "query_failures", "missing_calls",
                                          "timeouts", "marker_errors")), "failed stage")
    check((admission["diagnostic_calls"], admission["timed_calls"], admission["ordered_jena_cases"],
           admission["diagnostic_sessions"], admission["timed_sessions"]) == (240, 14400, 12, 10, 600),
          "admission census")
    return verify_records(refs, geometry, table("calls"), table("sessions"), table("receipts"),
                          table("markers"), admission)


def route_summary(archive):
    fields = ("cohort", "api", "sweep", "arm", "category", "observed_action", "trace_bins")
    counts = Counter()
    for (api, sweep, arm, key), values in archive.observed.items():
        ref = archive.refs[key]
        action = values["route"]
        bins = int(values["group"].split(",")[-1]) if action == "binned" else None
        counts[ref["cohort"], api, sweep, arm, ref["category"], action, bins] += 1
    return [dict(zip(fields, k), calls=n) for k, n in sorted(counts.items())]
