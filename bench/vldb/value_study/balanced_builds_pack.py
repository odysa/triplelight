"""Project the sealed local build receipts into a new public directory. No engines."""
import argparse
import gzip
import io
from math import isclose
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import balanced_builds as audit
from balanced_builds import decode, encode, read, require, sha

PRIOR = "study80-Main80-V24-bsbm-01"
EARLIER = "edfb1605941d80dd51f7bba1b7a95e64efd6166b50b6412aea1cbff1ddc37c28"
EXPANDED = "c571e025f9bb601f221af38af487733e85b4875269256d1265097e911e549c33"
REPORT = "06dabd98e56bbeeaa7eb729c56d98a16a5ccac0223ee8e2f4c9d6a72ef1ec362"
REVIEW = "30d2649dbbdae20949bbc9d5038e6cb74e1ec9d7511a71ac7759a6fd1eb61a50"
BUILDS = "df37ab66aadc530812aefe1b5147721b6321852a995b91a12a416a51f7aec9df"
BINDING = "789050efd4525025877fa74a428d6f3be6ef53c4900de8953aeb91061c44a3f6"


def take(data, names):
    return {name: data[name] for name in names.split()}


def check_manifest(folder, file, expected):
    # Authenticate the entire list before resolving any entry in it.
    lines = read(file, expected).decode("ascii").splitlines()
    pins = dict()
    for row in lines:
        h, name = row.split()
        require(name not in pins, "duplicate file")
        read(folder / name, h)
        pins[name] = h
    return pins


def program(root, label, plan):
    folder = root / ("build74-" + label)
    release = root / "qualification64" / label
    raw = read(folder / "receipt.json")
    receipt = decode(raw)
    source = read(folder / "source")
    toolchain = read(folder / "toolchain")
    require(receipt["kind"] == "values" and receipt["revision"] == plan["commit"]
            == source.decode().splitlines()[0] == read(release / "sha").decode().strip(), "release revision")
    manifest = read(release / "manifest", receipt["manifest"])
    read(folder / "release.jsonl", receipt["logs"]["release.jsonl"])
    binaries = {b["relative"]: b["sha256"] for b in receipt["binaries"]}
    require(binaries == {"triplelight": plan["server"], "examples/embedded_bench": plan["embedded"]}
            == {name: h for h, name in (s.split() for s in manifest.decode().splitlines())}, "release binding")
    items = receipt["artifacts"]
    require(len(items) == 12 and all(c["fresh"] is False for c in items), "build inventory")
    binary, = [c for c in items if c["target"] == "triplelight" and c["kind"] == ["bin"]]
    require(b"rustc 1.100.0 " in toolchain and b"aarch64-apple-darwin" in toolchain, "toolchain")
    return dict(revision=receipt["revision"], sha256=plan["server"], features=binary["features"],
                receipt=sha(raw), manifest=sha(manifest), compiler=sha(toolchain),
                sources=sha(source), release_log=receipt["logs"]["release.jsonl"])


def metadata(root, plan):
    charts = root / "checkpoints"
    build = charts / "confirm81-01"
    binding = charts / "paired81b"
    scripts = check_manifest(build, build / "SHA256SUMS", BUILDS)
    check_manifest(binding, binding / "SHA256SUMS", BINDING)
    read(charts / "confirm-plan81.md", "01eb1b87f237239d73527750d4dbacae3ded4cad5484ffd1844c2db04415cdaa")
    references = decode(read(binding / "pins.json"))
    study = root / "value-study80/bench/vldb/value_study"
    harness = check_manifest(study, charts / "study80-SHA256SUMS-02", references["manifest"])
    read(study / "oracle.tsv", references["oracle"])
    method = read(charts / "study-design81.md", references["design"])
    require(b"V24 failed 17 CLI tests" in method and b"Two storage trace tests" in method
            and b"6648ff7033187d7fd795b19955c47a8c3f606677" in method, "qualification note")
    primary = plan["primary"]
    registered = references["plans"]["bsbm"]
    require(primary == decode(read(root / (PRIOR + ".reg") / "registered.json", registered)),
            "different predecessor")
    fixture = decode(read(study / "sources.json", references["sources"]))["fixtures"]["bsbm"]
    require(all(fixture[k] == primary[k] for k in ("distinct", "lines", "source", "source_bytes"))
            and primary["suite"] == "bsbm" and primary["wire"] == "distinct", "graph binding")
    require(plan["scripts"] == take(scripts, "build.md build.py confirm.py") and plan["version"] == 1,
            "registration scripts")
    programs = {k: program(root, name, primary[k]) for k, name in (("main", "Main80"), ("candidate", "V24"))}
    require(programs["main"]["compiler"] == programs["candidate"]["compiler"], "compiler mismatch")
    pins = dict(plan=audit.PLAN, ledger=audit.LEDGER, earlier=EARLIER, expanded=EXPANDED,
                registration=registered, report=REPORT, review=REVIEW, build_scripts=BUILDS, helper=BINDING,
                collector=plan["scripts"], study=references["manifest"], fixture_file=references["sources"],
                method=references["design"], workload=harness["../workload.py"],
                generation=take(harness, "generators.py prep.py"),
                processes=take(harness, "inputs.py process.py"))
    scope = dict(control="Main80", candidate="V24", experimental=True, query_calls=0,
                 reported_cli_failures=17, reported_trace_tests=2,
                 unmeasured_test_revision="6648ff7033187d7fd795b19955c47a8c3f606677")
    return dict(pins=pins, fixture=fixture, programs=programs, same_boot=True, verify_program="candidate",
                scope=scope,
                options=take(primary, "threads build_mib batch_timeout_s wire"),
                platform=take(primary["host"], "arch cpu cpu_count python ram system"),
                design=take(plan, "schedule blocks labels settings"))


def earlier(root, primary, before):
    data = audit.unpack(read(root / (PRIOR + ".json.gz"), EARLIER), EXPANDED)
    require(data["plan"] == primary and list(audit.PRIOR) == primary["arms"], "earlier plan")
    previous = 0
    rows = []
    for r in data["records"]:
        require(r["boot"] == primary["host"]["boot"] and previous <= r["start_ns"] < r["end_ns"] <= before,
                "earlier boot or overlap")
        previous = r["end_ns"]
        rows.append(take(r, "trial slot arm build verify"))
    return rows


def observed(folder, plan, report):
    raw = folder / "raw"
    ledger = decode(read(folder / "ledger.json", audit.LEDGER))
    require(not folder.is_symlink() and not raw.is_symlink()
            and report["ledger"] == audit.LEDGER and report["issues"] == []
            and len(report["slots"]) == 65, "study coverage")
    names = {f"{i}-{j}" for i, row in enumerate(plan["schedule"]) for j in range(len(row))}
    require(set(raw.iterdir()) == {raw / name for name in names}, "slot directories")
    origin = report["slots"][0]["record"]["start"]
    slots = []
    for slot in report["slots"]:
        r = slot["record"]
        key = f"{r['block']}-{r['slot']}"
        folder = raw / key
        require(not folder.is_symlink() and r["boot"] == plan["primary"]["host"]["boot"], "boot mismatch")
        files = {f.name: sha(read(f)) for f in folder.iterdir()}
        require(sha(encode(r)) == files["result.json"] and slot["accepted"] is True and "error" not in r,
                "source outcome")
        require(isclose(slot["ingest"], audit.N * 1e9 / r["build"]["ns"], rel_tol=1e-14), "slot rate")
        item = take(r, "arm block slot build verify")
        item.update(start_ns=r["start"] - origin, end_ns=r["end"] - origin, raw_sha256=files["result.json"])
        require(files == audit.sidecars(item) and all(ledger[key + "/" + k] == v for k, v in files.items()),
                "build log or verification inventory")
        slots.append(item)
    return slots, origin


def agreement(data, report, review):
    groups, _ = audit.checked(data)
    require(review["issues"] == [] and review["slots"] == 65 and review["review"] is False,
            "prior audit issues")
    for name, rows in groups.items():
        b = [r["build"] for r in rows]
        require(report["arms"][name] == dict(
            accepted=8, rate=audit.N * 1e9 / median(x["ns"] for x in b),
            rss=max(x["peak_rss"] for x in b), scratch=max(x["scratch_bytes"] for x in b),
            manifest_count=1, bytes_per_triple=[b[0]["bytes"] / audit.N]), "original writer summary")
    for (left, right), pair, check in zip(audit.PAIRS, report["pairs"], review["pairs"], strict=True):
        values = audit.ratio_series(groups, left, right)
        outcome = audit.decision(values)
        require((pair["left"], pair["right"]) == (left, right)
                and pair["ratios"] == list(map(float, values)) and pair["stable"] == outcome
                and check == dict(blocks=list(range(1, 9)), delta=False, exact=outcome,
                                  median=str(median(values)), pair=[left, right], reported=outcome),
                "original or second paired review")


def collect(root):
    folder = root / "balance81-01"
    plan = decode(read(folder / "plan.json", audit.PLAN))
    report = decode(read(folder / "report.json", REPORT))
    review = decode(read(root / "balance81-review-01.json", REVIEW))
    for name in ("run-01.log", "audit-01.log", "review-01.json"):
        require(read(root / ("balance81-" + name + ".rc")) == b"0\n", "study stage failed")
    require(not read(root / "balance81-review-01.json.err"), "review errors")
    meta = metadata(root, plan)
    slots, origin = observed(folder, plan, report)
    log = "".join(f"{s['block']}-{s['slot']} {s['arm']} ok ok\n" for s in slots)
    require(read(root / "balance81-run-01.log") == (log + "ledger " + audit.LEDGER + "\n").encode(),
            "run coverage")
    require(read(root / "balance81-audit-01.log").startswith(f"report {REPORT} []\n".encode()), "audit seal")
    previous = earlier(root, plan["primary"], origin)
    result = dict(schema=audit.SCHEMA, metadata=meta, slots=slots, earlier=previous)
    agreement(result, report, review)
    return result


def package(data):
    raw = encode(data)
    require(sha(raw) == audit.RECORD, "different or unapproved public fields")
    output = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0, compresslevel=9) as stream:
        stream.write(raw)
    return {"records.json.gz": output.getvalue(), **audit.tables(data)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    files = package(collect(args.receipts))
    args.output.mkdir()
    for name, raw in files.items():
        with (args.output / name).open("xb") as stream:
            stream.write(raw)
        print(sha(raw), name)


if __name__ == "__main__":
    main()
