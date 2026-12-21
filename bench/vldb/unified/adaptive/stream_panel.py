"""Fresh process file ingestion and exact ordered equality, no source preload in window arms."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import platform
import statistics
import struct
import subprocess
import tempfile

import panel
import page_check
from panel import require

LIMITS = ["loaded", 1 << 20, 1 << 16, 1 << 12]
PAGE_LIMITS = ["loaded", 65536, "pages65536", 4096, "pages4096", 256, "pages256"]
HERE = Path(__file__).resolve().parent
FORMAT = "tl-adaptive-source-1"
PAGES = "tl-adaptive-source-2"


def fixture(path):
    with path.open("xb") as out:
        for i in range(1_000_000):
            out.write(struct.pack("<QQQ", (1 << 64)-1, (1 << 64)-1, i))
    return dict(rows=1_000_000, dump_sha256=panel.checksum(path), pattern="MAX,MAX,i")


def wide(path):
    with path.open("xb") as out:
        for x in range(250_000):
            base = x * 0x9e3779b97f4a7c15 % (1 << 62)
            for k in range(4):
                out.write(struct.pack("<QQQ", x // 2, x % 2, 4*base + k))
    return dict(rows=1_000_000, dump_sha256=panel.checksum(path), pattern="two predicates, wide IDs")


def schedule(header):
    for case in header["inputs"]:
        for reverse in [False, True]:
            for limit in header["limits"][::-1 if reverse else 1]:
                yield dict(case=case, reverse=reverse, cap=limit)


def check(header, sample, hashes):
    require(sample["status"] == 0 and not sample["timeout"] and "error" not in sample, "child")
    case, cap = sample["case"], sample["cap"]
    n = header["inputs"][case]["rows"]
    event, = sample["events"]
    require(event["rows"] == event["checked"] == event["decoded"] == n, "source mismatch")
    require(event["input_bytes"] == n*24, "framing mismatch")
    pages = str(cap).startswith("pages")
    limit = 0 if cap == "loaded" else int(str(cap).removeprefix("pages"))
    require(event["limit"] == limit, "cap mismatch")
    require(sample["scratch_length"] == event["scratch_bytes"] == 0, "unexpected spill")
    require(sample["rss"] > 0 and sample["user_s"] >= 0 and sample["sys_s"] >= 0, "resources")
    require(event["image_bytes"] == sample["image_length"] ==
            sum(event[k] for k in ("framing", "payload", "navigation", "replicas")), "image")
    require(event["parts"] > 0 and event["build_ns"] > 0 and event["verify_ns"] > 0, "timers")
    if header["format"] == PAGES:
        require(event["build_write_ns"] >= event["build_ns"] + event["write_ns"], "combined time")
    if pages:
        require(event["magic"] == "TLPAGE01" and event["write_ns"] == 0, "stream framing")
        count = (n + limit - 1) // limit
        require(event["windows"] == count, "incomplete windows")
        directory, nodes = 28, 0
        while count > 1:
            directory += count * 56
            count = (count + 63) // 64
            directory += count * 8
            nodes += count
        require(sample["source_audit"] == dict(nodes=nodes, windows=event["windows"], rows=n),
                "source authority")
        require(event["directory_bytes"] == directory and
                directory + event["window_bytes"] == event["image_bytes"], "directory")
    else:
        require(event["magic"] in ("TLTILE01", "TLTILE02") and event["write_ns"] > 0, "fragments")
    key = (case, "single" if not pages and (cap == "loaded" or cap >= n) else cap)
    digest = sample["image_sha256"]
    require(len(digest) == 64 and hashes.setdefault(key, digest) == digest, "image changed")


def replay(path):
    header, *samples, footer = map(json.loads, path.read_text().splitlines())
    require(header["format"] in (FORMAT, PAGES) and
            header["limits"] == (PAGE_LIMITS if header["format"] == PAGES else LIMITS), "header")
    require(footer["count"] == len(samples) and not footer["failures"], "failed starts")
    require(header["boot"] == footer["boot"] and header["binary"] == footer["binary"], "environment")
    groups, hashes = defaultdict(list), {}
    for row, expected in zip(samples, schedule(header), strict=True):
        require(all(row[k] == v for k, v in expected.items()), "schedule")
        check(header, row, hashes)
        groups[row["case"], row["cap"]].append(row)
    for (case, cap), starts in groups.items():
        event = starts[0]["events"][0]
        data = {k: event[k] for k in ("rows", "parts", "image_bytes", "scratch_bytes",
                                     "read_bytes", "sorted", "buffered")}
        timers = {k: statistics.median(s["events"][0][k] for s in starts)
                  for k in ("build_ns", "write_ns", "verify_ns")}
        if header["format"] == PAGES:
            timers["build_write_ns"] = statistics.median(s["events"][0]["build_write_ns"] for s in starts)
            data.update({k: event[k] for k in ("windows", "directory_bytes", "payload", "navigation")})
        yield dict(case=case, cap=cap, n=len(starts), **data, **timers,
                   rss=statistics.median(s["rss"] for s in starts),
                   process_cpu=statistics.median(s["user_s"]+s["sys_s"] for s in starts))


def run(args):
    binary = args.binary.resolve(strict=True)
    sources, data = {}, {}
    with tempfile.TemporaryDirectory(prefix="tl-source-") as tmp, args.ledger.open("x") as out:
        def append(row):
            print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
        for case in ["ontology", "citations"]:
            sources[case], data[case] = panel.training(args.input / ("l4-pilot-" + case))
        sources["huge"] = Path(tmp) / "star.bin"
        data["huge"] = fixture(sources["huge"])
        if args.paged:
            sources["wide"] = Path(tmp) / "wide.bin"
            data["wide"] = wide(sources["wide"])
        files = [*HERE.rglob("*.rs"), HERE / "panel.py", HERE / "page_check.py", Path(__file__), HERE.parent / "contract.rs",
                 HERE.parent / "operations.rs", HERE.parent / "permutations.rs"]
        header = dict(format=PAGES if args.paged else FORMAT, inputs=data,
                      limits=PAGE_LIMITS if args.paged else LIMITS, boot=panel.boot(),
                      os=platform.system(), machine=platform.machine(), kernel=platform.release(),
                      compiler=subprocess.check_output(["rustc", "+1.100.0", "-vV"], text=True).splitlines(),
                      binary=panel.checksum(binary), deadline=args.deadline,
                      revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip(),
                      code={str(p.relative_to(HERE.parent)): panel.checksum(p) for p in sorted(files)})
        append(header)
        hashes = {}
        count = failed = 0
        for sample in schedule(header):
            count += 1
            try:
                with tempfile.TemporaryDirectory(dir=tmp) as child:
                    scratch, image = [Path(child) / p for p in ("scratch", "image")]
                    sample.update(panel.attempt(binary, sources[sample["case"]], "stream", sample["cap"],
                                                args.deadline, [scratch, image]))
                    sample.update(image_sha256=panel.checksum(image), image_length=image.stat().st_size,
                                  scratch_length=scratch.stat().st_size)
                    if str(sample["cap"]).startswith("pages"):
                        name = sample["case"]
                        limit = int(str(sample["cap"]).removeprefix("pages"))
                        sample["source_audit"] = page_check.validate(sources[name], image, data[name]["rows"], limit)
                    check(header, sample, hashes)
            except Exception as error:
                sample["error"] = f"{type(error).__name__}: {error}"
                failed += 1
            finally:
                append(sample)
        append(dict(count=count, failures=failed, binary=panel.checksum(binary), boot=panel.boot()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--paged", action="store_true")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--deadline", type=float, default=180)
    arguments = parser.parse_args()
    if not arguments.replay:
        run(arguments)
    print(json.dumps(list(replay(arguments.ledger)), indent=2))

