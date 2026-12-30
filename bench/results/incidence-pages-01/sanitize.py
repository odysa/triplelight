"""Produce anonymous, independently recheckable raw measurements."""

from pathlib import Path
import argparse
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence import (
    CASES,
    HERE,
    LABELS,
    RANK,
    digest,
    file_id,
    identity,
    json_read,
    json_write,
    pick,
    read_csv,
    require,
    write_csv,
)

COLUMNS = json_read(HERE / "columns.json")
PHASES = {"build", "scan", "jump", "view", "cert", "probe", "pair", "page", *RANK}
ARMS = {
    "A",
    "B",
    "dual-stars-plain",
    "dual-stars-auto",
    "forward-auto",
    "dual-stars-unit",
    "reverse-auto",
    "stars-auto",
}
SLOT = re.compile(r"[0-9]+-[1-6]-(155|158)-([A-Za-z-]+)")
JOB = re.compile(r"(155|158)-[AB]-[0-9]+-[1-4]-(pages(?:-rank|-coalesced|-adaptive)?)")
NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?(?:e[-+]?[0-9]+)?")


def safe(key, value):
    """Only workload identifiers, hashes, numerical measurements and known enums."""
    require(re.fullmatch(r"[A-Za-z][A-Za-z_0-9-]*", key), "Unexpected column name")
    if value == "":
        return value
    if key in ("image_sha256", "sha256"):
        return digest(value)
    if key in ("slot", "control_slot", "proof_from"):
        match = SLOT.fullmatch(value)
        require(match and match[2] in ARMS, "Bad arm label")
    elif key == "directory":
        require(JOB.fullmatch(value), "Unexpected workload key")
    elif key in ("strategy", "stage", "phase"):
        require(value in PHASES, "Unknown phase")
    elif key in ("arm", "control"):
        require(value in ARMS, "Unknown control")
    elif key == "modes":
        require(re.fullmatch("[0-9]+(,[0-9]+){3}", value), "Invalid layout tags")
    elif key in ("status", "execution_status", "process_status"):
        require(value in {"ok", "pinned_reuse"}, "Report incomplete runs separately")
    else:
        require(NUMBER.fullmatch(value), f"Unapproved free text in {key}")
    return value


def clean(row, omit=()):
    return {k: safe(k, v) for k, v in row.items() if k not in omit}


def table(path, schema):
    rows = [clean(row, {"free_before"}) for row in read_csv(path)]
    require(list(rows[0]) == COLUMNS[schema].split(), "Unexpected CSV columns")
    return rows


def small_job(job, keys):
    fields = pick(job, keys)
    require(all(type(v) in (int, str) and str(v) for v in fields.values()), "Malformed job")
    clean({k: str(v) for k, v in fields.items()})
    return fields


def public_cases(cases):
    require(set(cases) == set(CASES), "Unknown workload")
    result = {}
    for key, c in cases.items():
        require(c["shape"] == "in_star", "Workload shape")
        out = pick(c, "rows count centers entries largest predicates offsets")
        for v in out.values():
            values = v if isinstance(v, list) else [v]
            require(all(type(x) is int and 0 <= x < (1 << 64) for x in values), "Invalid counts")
        result[key] = dict(
            **out,
            shape=c["shape"],
            source=file_id(c["source"]),
            certificate=file_id(c["certificate"]),
            pages=[file_id(q) for q in c["pages"]],
        )
    return result


def checks(extract, root, plan):
    rows = []
    for j in plan["jobs"]:
        k, slot = j["case"], j["slot"]
        c = plan["cases"][k]
        report = json_read(extract.parent / slot / "report.json")
        require(report["job"] == j and report["status"] == "ok", "Failed receipt")
        require(report["certificate"] == c["certificate"], "Certificate digest mismatch")
        image = file_id(report["image"])
        source = json_read(extract.parent / slot / "build" / "result.json")
        require(
            source["warm_input"] == c["source"] and source["file"] == image,
            "Warm source or build receipt mismatch",
        )
        p = json_read(extract.parent / slot / "pages" / "result.json")
        require(p["pages"] == c["pages"], "Page digest mismatch")
        fresh = report["proof_from"] == slot
        if fresh:
            q = json_read(extract.parent / slot / "cert" / "result.json")
            require(
                q["derived_pages"] == c["pages"] and q["certificate"] == c["certificate"],
                "Certificate reconstruction mismatch",
            )
        rows.append(
            dict(
                slot=slot,
                proof_from=safe("proof_from", report["proof_from"]),
                fresh=int(fresh),
                image_sha256=image["sha256"],
                certificate_sha256=c["certificate"]["sha256"],
                **{f"page_{i}": x["sha256"] for i, x in enumerate(p["pages"])},
            )
        )
    write_csv(root / "receipts.csv", rows)


def panel(extract, root):
    plan_file = extract.parent / "plan.json"
    p = json_read(plan_file)
    qa = json_read(extract / "qa.json")
    require(qa["complete"] and qa["plan"] == identity(plan_file), "Unsealed panel")
    require(qa["statuses"] == {"ok": len(p["jobs"])}, "Incomplete panel")
    out = pick(p, "arms calls design order_checks rect_version version watchdog width reserve_mib")
    require(set(p["arms"]) <= ARMS and p["design"] in ("latin", "williams"), "Unexpected panel")
    require(re.fullmatch(r"[0-9]+", p["rect_version"]), "Unrecognized reader")
    for k in ("calls", "version", "watchdog", "width", "reserve_mib"):
        require(type(out[k]) is int, "Non-integer parameter")
    require(p["order_checks"] is False, "Only pair evidence belongs here")
    out["binaries"] = {k: digest(p["binaries"][k]["sha256"]) for k in ("native", "rect")}
    out["cases"] = public_cases(p["cases"])
    out["jobs"] = [small_job(j, "arm block case position round seq slot") for j in p["jobs"]]
    root.mkdir()
    json_write(root / "plan.json", out)
    checks(extract, root, out)
    target = root / "extract"
    target.mkdir()
    counts = {}
    for t in ("calls", "contrasts", "pages", "processes", "runs", "summary"):
        name = t + ".csv"
        rows = table(extract / name, "panel/" + t)
        counts[t] = len(rows)
        write_csv(target / name, rows)
    require(qa["rows"] == counts, "Coverage changed")
    json_write(
        target / "qa.json",
        dict(complete=True, plan=identity(root / "plan.json"), rows=counts, statuses=qa["statuses"]),
    )
    return p["boot"], out


def rank(source, root, initial):
    raw = json_read(source / "plan.json")
    qa = json_read(source / "qa.json")
    require(qa["complete"] and qa["inputs_and_boot_intact"], "Rank inputs changed")
    require(qa["statuses"] == {"ok": len(raw["jobs"])}, "Incomplete rank run")
    require(raw["design"] == "williams" and not raw["trace"], "Expected untraced Williams run")
    require(
        type(raw["watchdog"]) is int and type(raw["fresh_certificate"]) is bool,
        "Unexpected rank configuration",
    )
    require(public_cases(raw["inputs"]) == initial["cases"], "Rank reference workload")
    images = {
        f"{k}-{arm}": file_id(raw["prior_images"][f"{k}-{arm}"]["file"])
        for k in CASES
        for arm in ("A", "B")
    }
    out = dict(
        design=raw["design"],
        trace=False,
        watchdog=raw["watchdog"],
        fresh_certificate=raw["fresh_certificate"],
        binary=digest(raw["build"]["binary"]),
        adapter=digest(raw["build"]["adapter_patch"]),
        driver=digest(raw["driver"]),
        cases=initial["cases"],
        images=images,
        jobs=[small_job(j, "arm case round position strategy directory") for j in raw["jobs"]],
    )
    for job in out["jobs"]:
        case = initial["cases"][job["case"]]
        run = json_read(source / job["directory"] / "result.json")
        require(run["status"] == "ok" and run["pages"] == case["pages"], "Rank page digest mismatch")
    root.mkdir()
    json_write(root / "plan.json", out)
    for key in ("processes", "matched", "pages"):
        path = source / f"{key}.csv"
        rows = table(path, "rank/" + key)
        write_csv(root / path.name, rows)
    require(
        qa["page_calls"] == len(raw["jobs"]) * 7
        and qa["matched_quartets"] * len(RANK) == qa["page_calls"],
        "Incomplete rank requests",
    )
    json_write(
        root / "qa.json",
        pick(qa, "complete statuses page_calls matched_quartets inputs_and_boot_intact trace"),
    )
    return raw["boot"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("initial_extract", "revised_extract", "rank_root", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.mkdir()
    roots = [args.initial_extract, args.revised_extract]
    primary, revised = [
        panel(src, args.output / label) for label, src in zip(LABELS, roots, strict=True)
    ]
    require(primary[1]["cases"] == revised[1]["cases"], "Workloads differ")
    other = rank(args.rank_root, args.output / "rank", primary[1])
    require(all(isinstance(x, str) and x for x in (primary[0], revised[0], other)), "Missing boot data")
    json_write(
        args.output / "scope.json",
        {
            "same_boot_in_original_plans": len({primary[0], revised[0], other}) == 1,
            "same_native_reader_in_panels": primary[1]["binaries"]["native"]
            == revised[1]["binaries"]["native"],
        },
    )


if __name__ == "__main__":
    main()
