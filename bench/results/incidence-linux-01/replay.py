"""Recompute 100M index, construction and ordered export tables from public receipts."""

import csv
import hashlib
import re
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROWS = 100_000_000
SIZE = 24 * ROWS
RAW_SHA = "722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c"
OBS_SHA = "2382f2ad9cdc774c3686d6b13782c417c2680c298d6a43c0c38ca3917b27437f"
ARC_SHA = "f671c80e63b6874588fe0c7afa64dca8b09f49d1b65c13f470442a1dda4a2cef"
ARMS = ("A", "dual-stars:auto", "forward:auto", "smallest:auto", "B", "dual-stars:plain")
STAR = ARMS[1]
NATIVE = {"A": "A-production", "B": "B-independent"}
ORDERS = ("SPO", "PSO", "POS", "OSP", "SOP", "OPS")
SEED = (1, 0, 4, 3, 5, 2)
HOLDS = ("SOP-1", "OPS-1")
CACHES = ("cold", "warm")
ALIGN = (("cold", "source"), ("cold", "aligned"), ("warm", "aligned"), ("warm", "source"))
COUNT_FIELDS = "wall_ns max_rss_bytes temporary_peak_sampled_bytes temporary_samples minor_faults major_faults in_blocks out_blocks".split()
DATA = ("runs", "indexes", "builds", "streams", "references", "pins")


def check(cond, why):
    if not cond:
        raise ValueError(why)


def layout():
    for i, state in enumerate(CACHES):
        for j, arm in enumerate(ARMS if i == 0 else ARMS[::-1]):
            yield f"{i + 1}-{j + 1}", arm, state


def orders():
    for i, order in enumerate(ORDERS):
        yield order, SEED[i:] + SEED[:i]


def schedule():
    for name, arm, state in layout():
        yield name, "layout", arm, "", state
    for i, (state, mode) in enumerate(ALIGN):
        yield f"pair-{i}", mode, STAR, "", state
    for order, ids in orders():
        for i in ids:
            yield f"{order}-{i + 1}", "export", ARMS[i], order, "warm"
            if i == ids[0]:
                yield f"{order}-ref", "reference", ARMS[i], order, "warm"
    for name in HOLDS:
        yield name[:3] + "-check", "posthoc", "A", name[:3], "warm"


def write(folder, tables):
    folder.mkdir()
    for name, records in tables.items():
        with (folder / (name + ".csv")).open("x", encoding="ascii", newline="") as f:
            w = csv.DictWriter(f, records[0].keys(), lineterminator="\n")
            w.writeheader()
            for row in records:
                check(row.keys() == records[0].keys(), name)
                check(
                    all(re.fullmatch(r"[A-Za-z0-9_:.,\-]*", str(x)) for x in row.values()),
                    "nonportable field",
                )
                w.writerow(row)


def load(folder):
    tables = {}
    for name in DATA:
        with (folder / (name + ".csv")).open(encoding="ascii", newline="") as f:
            reader = csv.DictReader(f)
            check(len(reader.fieldnames) == len(set(reader.fieldnames)), name)
            records = list(reader)
            for row in records:
                check(None not in row and None not in row.values(), "ragged table")
            tables[name] = records
    return tables


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_seal():
    listed = {}
    for line in (HERE / "SHA256SUMS").read_text("ascii").splitlines():
        sha, name = line.split("  ")
        check(name not in listed and valid(sha), "seal")
        listed[name] = sha
    for key in DATA:
        name = f"data/{key}.csv"
        check(digest(HERE / name) == listed.get(name), name)


def valid(sha):
    return bool(re.fullmatch("[0-9a-f]{64}", sha))


def by(rows, key, expected):
    check([r[key] for r in rows] == list(expected), key + " sequence")
    return {r[key]: r for r in rows}


def number(row, key):
    value = row[key]
    check(re.fullmatch("0|[1-9][0-9]*", value), key)
    return int(value)


def ratio(x, y, places=6):
    return f"{Decimal(x) / Decimal(y):.{places}f}"


def rate(ns):
    return ratio(ROWS * 1000, ns)  # million triples per second


def indexes(rows):
    table = by(rows, "arm", ARMS)
    sizes = {}
    for arm, r in table.items():
        native = arm in NATIVE
        check(valid(r["image_sha256"]) and number(r, "rows") == ROWS, arm)
        size = number(r, "bytes")
        permutation_count = 4 if arm == "A" else 6
        header = 96 + 56 * permutation_count if native else 24 + 32 * 7777
        check(number(r, "headers") == header and number(r, "navigation") > 0, "image framing")
        body = number(r, "payload") + number(r, "replicas") if native else number(r, "incidence")
        check(size == header + number(r, "navigation") + body, arm + " byte accounting")
        if native:
            check(number(r, "navigation") == 36 * ((ROWS + 255) // 256) * permutation_count, "V5 pages")
            check(
                all(r[k] == "" for k in ("predicates", "members", "groups", "modes", "incidence")), arm
            )
        else:
            modes = list(map(int, r["modes"].split(",")))
            check(
                len(modes) == 4 and min(modes) >= 0 and sum(modes) == number(r, "predicates") == 7777,
                arm,
            )
            check(0 < number(r, "groups") <= ROWS and 0 < number(r, "members") <= 2 * ROWS, arm)
            check(r["payload"] == r["replicas"] == "", arm)
            if arm.startswith("dual-stars"):
                check(modes[3] == 7777 and number(r, "members") == ROWS + number(r, "groups"), arm)
            if arm == "forward:auto":
                check(modes[1] == 7777, arm)
        sizes[arm] = size - (96 if native else 0)
    check(len(set(r["image_sha256"] for r in rows)) == 6, "image identities")
    check(table["A"]["payload"] == table["B"]["payload"], "SPO payload")
    return sizes, [
        dict(
            arm=arm,
            stored_bytes=r["bytes"],
            index_bytes=sizes[arm],
            index_B_per_triple=ratio(sizes[arm], ROWS, 8),
            B_per_triple_with_envelope=ratio(int(r["bytes"]), ROWS, 8),
            index_fraction_A=ratio(sizes[arm], sizes["A"]),
            index_fraction_B=ratio(sizes[arm], sizes["B"]),
        )
        for arm, r in table.items()
    ]


def processes(rows, images):
    trials = list(schedule())
    runs = by(rows, "trial", (t[0] for t in trials))
    seen = set()
    empty = hashlib.sha256(b"").hexdigest()
    for name, phase, arm, order, state in trials:
        row = runs[name]
        check([row[x] for x in ("phase", "arm", "order", "cache")] == [phase, arm, order, state], name)
        check(row["process"] == "ok" and row["exit_code"] == "0", name + " exit")
        check(all(valid(row[k + "_sha256"]) for k in ("run", "stdout", "stderr")), name + " digests")
        check(row["run_sha256"] not in seen, "duplicate process receipt")
        seen.add(row["run_sha256"])
        warning = name in HOLDS
        check(
            (number(row, "stderr_bytes") > 0) == warning and (row["stderr_sha256"] != empty) == warning,
            "stderr",
        )
        check(number(row, "stdout_bytes") > 0 and row["stdout_sha256"] != empty, "stdout")
        timeout = 480 if order else 900
        check(
            number(row, "timeout_s") == timeout and 0 < number(row, "wall_ns") < timeout * 10**9,
            name + " clock",
        )
        check(
            number(row, "max_rss_bytes") > 0 and number(row, "temporary_samples") > 0,
            name + " resources",
        )
        for key in COUNT_FIELDS:
            number(row, key)
        for key in ("user_s", "system_s"):
            val = Decimal(row[key])
            check(val.is_finite() and val >= 0, key)
        pages = (
            (number(images[arm], "bytes") + 4095) // 4096 if phase == "export" else (SIZE + 4095) // 4096
        )
        extra = (SIZE + 4095) // 4096 if phase in ("reference", "posthoc") else 0
        check(
            [number(row, k) for k in ("pages", "resident", "extra_pages", "extra_resident")]
            == [pages, pages if state == "warm" else 0, extra, extra],
            "cache " + name,
        )
    return runs


def constructions(rows, images, runs, sizes):
    raw = by(rows, "trial", (k for k, r in runs.items() if not r["order"]))
    output = []
    groups = {}
    for name, r in raw.items():
        t = runs[name]
        arm = t["arm"]
        phase = t["phase"]
        check(r["gate"] == "ok" and r["same_bytes_checked"] == str(int(phase != "layout")), "build gate")
        check(all(r[k] == images[arm][k] for k in ("bytes", "image_sha256", "rows")), "duplicate build")
        phases = [number(r, k) for k in ("load_ns", "construct_ns", "persist_ns")]
        sync = number(r, "through_sync_ns")
        wall = number(t, "wall_ns")
        check(min(phases) > 0 and sum(phases) <= sync <= wall, "build timing")
        if arm not in NATIVE:
            check(sum(phases) == sync, "through sync")
        groups[(phase, arm, t["cache"])] = t
        output.append(
            dict(
                trial=name,
                phase=phase,
                arm=arm,
                cache=t["cache"],
                index_bytes=sizes[arm],
                wall_s=ratio(wall, 10**9, 9),
                wall_Mtriple_s=rate(wall),
                through_sync_Mtriple_s=rate(sync),
                unassigned_internal_ns=sync - sum(phases),
                process_minus_internal_ns=wall - sync,
                rss_bytes=t["max_rss_bytes"],
                sampled_scratch_bytes=t["temporary_peak_sampled_bytes"],
            )
        )
    contrasts = []
    for state in CACHES:
        for phase, arm, control, baseline in [
            ("layout", a, "layout", b) for a in ARMS if a not in NATIVE for b in ("A", "B")
        ] + [
            ("layout", STAR, "layout", "dual-stars:plain"),
            ("layout", "smallest:auto", "layout", STAR),
            ("aligned", STAR, "source", STAR),
        ]:
            treatment = groups[phase, arm, state]
            base = groups[control, baseline, state]
            contrasts.append(
                dict(
                    cache=state,
                    trial=treatment["trial"],
                    phase=phase,
                    arm=arm,
                    base_trial=base["trial"],
                    base_phase=control,
                    base_arm=baseline,
                    index_ratio=ratio(sizes[arm], sizes[baseline]),
                    wall_ratio=ratio(int(treatment["wall_ns"]), int(base["wall_ns"])),
                    throughput_ratio=ratio(int(base["wall_ns"]), int(treatment["wall_ns"])),
                    rss_ratio=ratio(int(treatment["max_rss_bytes"]), int(base["max_rss_bytes"])),
                    sampled_scratch_delta_bytes=int(treatment["temporary_peak_sampled_bytes"])
                    - int(base["temporary_peak_sampled_bytes"]),
                )
            )
    return output, contrasts


def verify_reference(ref, name, trial, phase, runs):
    order = runs[name]["order"]
    check(
        ref["stream"] == name and ref["order"] == order and runs[trial]["phase"] == phase,
        "proof linkage",
    )
    check(
        ref["source_sha256"] == RAW_SHA
        and ref["match"] == "ok"
        and number(ref, "rows") == ROWS
        and number(ref, "bytes") == SIZE,
        "raw proof",
    )
    tuples = []
    for key in ("first", "last"):
        values = tuple(map(int, ref[key].split(",")))
        check(len(values) == 3 and 0 < min(values) <= max(values) < 2**64, key)
        tuples.append(values)
    check(tuples[0] < tuples[1], "endpoints")


def exports(rows, proofs, runs, images):
    scans = by(rows, "trial", (k for k, t in runs.items() if t["phase"] == "export"))
    refs = by(proofs, "trial", (k for k, t in runs.items() if t["phase"] in ("reference", "posthoc")))
    matches = []
    metrics = []
    totals = {"sorted reference": 0, "byte comparison": 0, "posthoc": 0}
    for order, ids in orders():
        anchor = f"{order}-{ids[0] + 1}"
        original = f"{order}-ref"
        verify_reference(refs[original], anchor, original, "reference", runs)
        anchor_sha = scans[anchor]["output_sha256"]
        check(valid(anchor_sha) and (order != "SPO" or anchor_sha == RAW_SHA), "anchor digest")
        for i in ids:
            name = f"{order}-{i + 1}"
            s = scans[name]
            t = runs[name]
            arm = t["arm"]
            check(s["image_sha256"] == images[arm]["image_sha256"], name + " input")
            check(
                s["order"] == order and number(s, "rows") == ROWS and number(s, "output_bytes") == SIZE,
                name + " volume",
            )
            check(s["output_sha256"] == anchor_sha, "ordered output " + name)
            held = name in HOLDS
            gate = "unverified" if held else "ok"
            kind = "posthoc" if held else "sorted reference" if name == anchor else "byte comparison"
            witness = f"{order}-check" if held else original if name == anchor else anchor
            check(
                s["gate"] == gate and s["original_witness"] == ("" if held else witness),
                name + " original gate",
            )
            check(
                s["warning"] == ("derived_regroup_scratch" if held else "")
                and s["posthoc_witness"] == (witness if held else ""),
                name + " hold",
            )
            if held:
                verify_reference(refs[witness], name, witness, "posthoc", runs)
                check(
                    all(refs[witness][k] == refs[original][k] for k in ("first", "last")),
                    "recheck endpoints",
                )
            totals[kind] += 1
            opened = number(s, "open_ns")
            scan = number(s, "scan_ns")
            wall = number(t, "wall_ns")
            check(min(opened, scan) > 0 and opened + scan <= wall, name + " scan timing")
            if arm in NATIVE:
                check(s["runs"] == s["max_fibers"] == "", name)
            else:
                check(0 < number(s, "max_fibers") <= number(s, "runs") <= ROWS, name)
            a = f"{order}-1"
            b = f"{order}-5"
            metrics.append(
                dict(
                    trial=name,
                    order=order,
                    arm=arm,
                    gate=gate,
                    proof=kind.replace(" ", "_"),
                    witness=witness,
                    wall_s=ratio(wall, 10**9, 9),
                    wall_Mtriple_s=rate(wall),
                    open_s=ratio(opened, 10**9, 9),
                    scan_s=ratio(scan, 10**9, 9),
                    scan_Mtriple_s=rate(scan),
                    other_ns=wall - opened - scan,
                    rss_bytes=t["max_rss_bytes"],
                    sampled_scratch_bytes=t["temporary_peak_sampled_bytes"],
                    wall_ratio_A=ratio(wall, int(runs[a]["wall_ns"])),
                    A_gate=scans[a]["gate"],
                    wall_ratio_B=ratio(wall, int(runs[b]["wall_ns"])),
                    scan_ratio_A=ratio(scan, int(scans[a]["scan_ns"])),
                    scan_ratio_B=ratio(scan, int(scans[b]["scan_ns"])),
                )
            )
        matches.append(
            dict(
                order=order,
                anchor=anchor,
                primary_checks=1,
                primary_file_comparisons=5 - int(order + "-1" in HOLDS),
                posthoc_checks=int(order + "-1" in HOLDS),
                sha256=anchor_sha,
                bytes_per_output=SIZE,
            )
        )
    check(totals == {"sorted reference": 6, "byte comparison": 28, "posthoc": 2}, "gate counts")
    check(len({r["sha256"] for r in matches}) == 6, "distinct order digests")
    volume = [
        dict(route=k.replace(" ", "_"), streams=n, triples=n * ROWS, candidate_bytes=n * SIZE)
        for k, n in totals.items()
    ]
    return metrics, matches, volume


def scan_summary(runs, metrics):
    summary = []
    for cohort, orders_ in [("common_primary", ORDERS[:4]), ("including_posthoc", ORDERS)]:
        for arm in ARMS:
            rows = [m for m in metrics if m["arm"] == arm and m["order"] in orders_]
            raw = [runs[m["trial"]] for m in rows]
            wall = sum(int(t["wall_ns"]) for t in raw)
            baseline = [sum(int(runs[f"{order}-{n}"]["wall_ns"]) for order in orders_) for n in (1, 5)]
            # Printed phase seconds retain all nine decimal places, as do the totals.
            phase_times = {k: sum(Decimal(m[k]) for m in rows) for k in ("open_s", "scan_s")}
            summary.append(
                dict(
                    cohort=cohort,
                    arm=arm,
                    orders=len(rows),
                    held=sum(m["gate"] != "ok" for m in rows),
                    wall_total_s=ratio(wall, 10**9, 9),
                    open_total_s=str(phase_times["open_s"]),
                    scan_total_s=str(phase_times["scan_s"]),
                    other_total_s=ratio(sum(int(m["other_ns"]) for m in rows), 10**9, 9),
                    wall_Mtriple_s=ratio(ROWS * len(rows) * 1000, wall),
                    wall_ratio_A=ratio(wall, baseline[0]),
                    wall_ratio_B=ratio(wall, baseline[1]),
                    largest_rss_bytes=max(int(r["max_rss_bytes"]) for r in raw),
                    largest_sampled_scratch_bytes=max(
                        int(r["temporary_peak_sampled_bytes"]) for r in raw
                    ),
                )
            )
    return summary


def coverage(raw):
    records = []
    groups = {}
    for row in raw:
        groups.setdefault((row["phase"], row["cache"]), []).append(row)
    for (phase, cache), rows in groups.items():
        records.append(
            dict(
                phase=phase,
                cache=cache,
                children=len(rows),
                warnings=sum(int(t["stderr_bytes"]) > 0 for t in rows),
                with_reads=sum(int(t["in_blocks"]) > 0 for t in rows),
                with_major_faults=sum(int(t["major_faults"]) > 0 for t in rows),
                sum_wall_s=ratio(sum(int(t["wall_ns"]) for t in rows), 10**9, 9),
                largest_rss_bytes=max(int(t["max_rss_bytes"]) for t in rows),
                largest_sampled_scratch_bytes=max(int(t["temporary_peak_sampled_bytes"]) for t in rows),
            )
        )
    return records


def summarize(data):
    pins = {p["name"]: p["sha256"] for p in data["pins"]}
    check(len(pins) == len(data["pins"]) and all(valid(h) for h in pins.values()), "pins")
    check(
        pins["projection"] == RAW_SHA and pins["capture"] == ARC_SHA and pins["observations"] == OBS_SHA,
        "provenance",
    )
    sizes, idx = indexes(data["indexes"])
    images = {r["arm"]: r for r in data["indexes"]}
    runs = processes(data["runs"], images)
    builds, comparisons = constructions(data["builds"], images, runs, sizes)
    scans, proof, vol = exports(data["streams"], data["references"], runs, images)
    return dict(
        storage=idx,
        construction=builds,
        build_ratios=comparisons,
        exports=scans,
        order_summary=scan_summary(runs, scans),
        proofs=proof,
        volume=vol,
        coverage=coverage(data["runs"]),
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: replay.py NEW_RESULTS_DIRECTORY")
    validate_seal()
    write(Path(sys.argv[1]), summarize(load(HERE / "data")))
