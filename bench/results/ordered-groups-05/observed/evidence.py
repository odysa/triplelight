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
MEASUREMENT_SEAL = "2ad6a1bc530e8f12388af8ca8d49fb152734c6ebf4564b41b734758c6212f60d"
PANEL_SEAL = "cd4b33088add815a341a64fb9bffa75bdb651717cc96510760312ecb21dab8cd"
APIS = ("ids", "http")
ARMS = "FVXS"
CASES = ("ridgeok", "ridgelate", "foldok", "foldlate", "denseok", "denselate")
BLOCKS = range(24)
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
    check(len(expected) == len(geometry) == manifest["cases"] == 36, "case census")
    check(tuple(k for k in expected if expected[k]["timed"] == "1") == CASES, "timing subset")
    requests = (root / "requests.tsv").read_text(encoding="ascii").splitlines()
    check([r.split("\t")[0] for r in requests] == list(expected), "request order")
    check((root / "timed.tsv").read_text(encoding="ascii").splitlines() == requests[:6],
          "timing text")
    for key, r in expected.items():
        check(r["rows"] == geometry[key]["rows"] and r["sha256"] == r["body_sha256"],
              "answer reference", key)
    for ok, late in zip(CASES[::2], CASES[1::2], strict=True):
        a, b = geometry[ok], geometry[late]
        for field in ("bag_sha256", "matches", "rows", "unique_keys", "candidates", "outer", "inner"):
            check(a[field] == b[field], "unmatched control", ok, late, field)
        check((a["strict_crossings"], b["strict_crossings"]) == ("0", "1")
              and a["first_wrong"] == "-1" and int(b["first_wrong"]) >= 0
              and expected[ok]["body_bytes"] == expected[late]["body_bytes"]
              and expected[ok]["body_sha256"] != expected[late]["body_sha256"], "late control", ok)
    return expected, geometry


def treatment(arm, category):
    if category == "page":
        return "page"
    if arm == "F":
        return "packed"
    if category == "visible" or (arm == "X" and category == "admit"):
        return "observed" if arm == "X" else "visible"
    return "fallback"


def layout(block, refs):
    if block < 0:
        keys = tuple(k for k, r in refs.items() if (r["category"] == "page") == (block == -1))
        return APIS[block + 2], ARMS, keys
    pair, reverse = divmod(block, 2)
    lead = APIS[(pair % 2) ^ (pair >= 6)]
    order = "".join(ARMS[(j + pair) % 4] for j in (0, 1, 3, 2))
    keys = tuple(CASES[(j + pair % 3) % 6] for j in (0, 1, 5, 2, 4, 3))
    return (lead, order[::-1], keys[::-1]) if reverse else (lead, order, keys)


def assignment(refs):
    for block in range(-2, 24):
        lead, order, keys = layout(block, refs)
        for api in APIS if lead == "ids" else APIS[::-1]:
            for position, arm in enumerate(order if api == "ids" else order[::-1]):
                yield block, lead, api, position, arm, keys


def markers(row):
    """Decode the counter dictionary to check every numeric field in order."""
    route = row["route"]
    if route == "page":
        check(not any(row[k] for k in ("bridge", "packed", "group")), "unexpected page trace")
        return []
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
        if route != "packed":
            fields += "inner runs mixed".split()
        fields = zip(fields, row["group"].split(","), strict=True)
        lines.append(f"GROUP253 {route} " + " ".join(f"{k}={v}" for k, v in fields))
    return lines


def observed_signature(row, ref, arm):
    target = treatment(arm, ref["category"])
    check(row["route"] == target, "wrong diagnostic route", arm, ref["name"])
    lines = markers(row)
    selector = "V" if arm == "S" else arm
    expected = json.loads(ref["markers_" + selector])
    check(len(expected) == len(lines) and all(re.fullmatch(pattern, line)
          for pattern, line in zip(expected, lines)), "marker mismatch", arm, ref["name"])
    return lines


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
    for (block, lead, api, rank, arm, keys), entry in zip(assignment(refs), sessions, strict=True):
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
    check(len(timed) == 2304 and len(observed) == 576 and len(processes) == 192, "incomplete study")
    differences = sum(observed[api, s, "V", k] != observed[api, s, "S", k]
                      for api, s, k in product(APIS, PASSES, refs))
    check(differences == admission["sham_marker_differences"] == 0, "V/S discrepancy")
    check(sum(int(refs[row["key"]]["rows"]) for row in timed.values()) == admission["timed_rows"]
          and sum(int(refs[row["key"]]["body_bytes"]) for row in timed.values())
          == admission["timed_body_bytes"], "response totals")
    return Archive(refs, geometry, timed, processes, observed, admission)


def load(source=ROOT / "source"):
    refs, geometry = enrollment(source)
    admission = json.loads((MEASUREMENTS / "admission.json").read_bytes())
    check(admission["format"] == "ordered-groups-05" and
          all(admission[k] is True for k in ("shared_boot", "shared_store", "shared_build",
                                             "complete_graph_export")), "admission")
    check(all(admission[k] == 0 for k in ("dispatch_failures", "query_failures", "missing_calls",
                                          "timeouts", "marker_errors")), "failed stage")
    check((admission["diagnostic_calls"], admission["timed_calls"], admission["ordered_jena_cases"],
           admission["diagnostic_sessions"], admission["timed_sessions"]) == (576, 2304, 36, 16, 192),
          "admission census")
    return verify_records(refs, geometry, table("calls"), table("sessions"), table("receipts"),
                          table("markers"), admission)


def route_summary(archive):
    fields = ("api", "sweep", "arm", "category", "observed_action", "selected")
    counts = Counter()
    for (api, sweep, arm, key), values in archive.observed.items():
        ref = archive.refs[key]
        counts[api, sweep, arm, ref["category"], values["route"], int(ref["timed"])] += 1
    return [dict(zip(fields, k), calls=n) for k, n in sorted(counts.items())]
