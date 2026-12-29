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
MEASUREMENT_SEAL = "af2725fa1c8edb25f399882a83adabdbc66027541e2a756f34f13a501fd735bb"
PANEL_SEAL = "a53474523349db9b1b700b1715db48ae48680b09c717cd27d7bc2edde9c21254"
APIS = ("ids", "http")
PRIOR_REQUESTS = "98651526aaa7921cf10e1669b81bf92f6e7d8afbc3efbf4591677fccfab5e762"
PRIOR_ANSWERS = "209b0aac1acd6d7975e12bf733aa197f8857aedd09a365533aa7c3a2b8186346"
ARMS = "FTXZS"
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
    check_geometry(expected, geometry)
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
        check(refs[k]["markers_F"] == refs[k]["markers_S"], "packed control", k)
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
    if arm == "X":
        return "observed" if category == "admit" else "fallback"
    if arm == "Z":
        return "guarded" if category == "admit" else "guarded-packed"
    return "weighted" if arm == "T" else "packed"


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
    if route == "fallback":
        lines.append("BRIDGE190 fallback")
    if row["packed"]:
        fields = "rows runs keys distinct varying passes".split()
        fields = zip(fields, row["packed"].split(","), strict=True)
        lines.append("ORDERED223 packed " + " ".join(f"{k}={v}" for k, v in fields))
    if row["group"]:
        fields = "rows matches encoded".split()
        if route in ("weighted", "guarded-packed"):
            fields += "weighted pushes".split()
        elif route != "packed":
            fields += "inner runs mixed".split()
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
    """Check original gate conditions separately from archival counter agreement."""
    for key in CASES:
        producer = {archive.observed[api, s, arm, key]["bridge"]
                    for api, s, arm in product(APIS, PASSES, ARMS)}
        check(len(producer) == 1, "inconsistent producer", key)
        g = archive.geometry[key]
        common = ",".join(g[field] for field in ("rows", "matches", "encoded"))
        weight = common + "," + g["weighted"] + "," + g["pushes"]
        direct = common + "," + ",".join(g[field] for field in ("inner", "runs", "mixed"))
        for api, s in product(APIS, PASSES):
            m = {arm: archive.observed[api, s, arm, key] for arm in ARMS}
            check(m["F"]["group"] == m["S"]["group"] == common, "packed counts", key)
            check(m["T"]["group"] == weight, "weighted counts", key)
            if m["X"]["route"] == "observed":
                check(m["X"]["group"] == m["Z"]["group"] == direct, "direct emission", key)
            else:
                check(m["X"]["route"] == "fallback" and m["Z"]["route"] == "guarded-packed"
                      and m["Z"]["group"] == weight, "weighted recovery", key)
    # Observed F/S agreement is stronger than the registered packed-expression bounds.
    different = sum(archive.observed[api, s, "F", k] != archive.observed[api, s, "S", k]
                    for api, s, k in product(APIS, PASSES, CASES))
    check(different == archive.admission["sham_marker_differences"] == 0, "F/S marker drift")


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


def load(source=ROOT / "source"):
    refs, geometry = enrollment(source)
    admission = json.loads((MEASUREMENTS / "admission.json").read_bytes())
    check(admission["format"] == "weighted-order-v1" and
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
    fields = ("cohort", "api", "sweep", "arm", "category", "nonuniform", "observed_action")
    counts = Counter()
    for (api, sweep, arm, key), values in archive.observed.items():
        ref = archive.refs[key]
        mixed = int(key in PRIMARY[:4])
        counts[ref["cohort"], api, sweep, arm, ref["category"], mixed, values["route"]] += 1
    return [dict(zip(fields, k), calls=n) for k, n in sorted(counts.items())]
