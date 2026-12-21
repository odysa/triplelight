"""Collect and check every physical seed-alias control on one fixed release."""

from argparse import ArgumentParser
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .role_costs import require
from .role_prices import digest
from .role_seed_alias import PIN, WORKER, schedule
from .role_support_family import write


CONTROL = "e25aa3b062cfc8fa08631fe376e6a7aa232587e8d17e1639a20b1b16cc8bca4f"
RECEIPTS = PIN.with_name("seed-alias-results.json.gz")
CHECKSUM = "602ea568660b28a8bfcc17412489a64d60bbfb69a1c33ca7dffc7c17af7e312a"


def call(command, settings):
    environment = {"PATH": os.defpath, **settings}
    try:
        run = subprocess.run(command, env=environment, capture_output=True, timeout=180, text=True)
        return dict(exit=run.returncode, stdout=run.stdout, stderr=run.stderr)
    except subprocess.TimeoutExpired as error:
        return dict(exit=None, stdout=(error.stdout or b"").decode(),
                    stderr=(error.stderr or b"").decode())


def collect(program, output):
    run_trials(program, output, dict(binary=WORKER, plan=CONTROL, schema="role-supplement-v1"),
               lambda _name, case: schedule(case))


def run_trials(program, output, header, jobs):
    """Record all four immutable inputs, preserving failed attempts and worker output."""
    spec = registration()
    require(digest(program.read_bytes()) == header["binary"], "unregistered worker")
    with output.open("xb") as handle, gzip.GzipFile(filename="", fileobj=handle, mode="wb",
                                                    mtime=0) as archive:
        def emit(record):
            archive.write((json.dumps(record, sort_keys=True, separators=(",", ":"))+"\n").encode())
            archive.flush()

        emit(header)
        for name, case in spec["cases"].items():
            with TemporaryDirectory() as folder:
                root = Path(folder)
                rows = root / "rows.bin"
                write(case["triples"], rows)
                require(digest(rows.read_bytes()) == case["rows_sha256"], "fixture hash")
                for arm in ("role", "joint"):
                    image = root / (arm+".img")
                    result = call([program, "G-"+arm, "build", rows, image], spec["settings"])
                    checksum = digest(image.read_bytes()) if image.is_file() else None
                    emit(dict(result=result, arm=arm, case=name, image=checksum))
                for arm, _, _, q, _, _ in jobs(name, case):
                    request = root / "request.json"
                    request.write_text(json.dumps(q, sort_keys=True, separators=(",", ":"))+"\n")
                    result = call([program, "G-"+arm, "reach", root / (arm+".img"), request],
                                  spec["settings"])
                    emit(dict(result=result, arm=arm, case=name, request=q))
    require(digest(program.read_bytes()) == header["binary"], "worker changed")


def registration():
    content = PIN.read_bytes()
    require(digest(content) == CONTROL, "registration digest")
    return json.loads(content)



def output(receipt, name, arm):
    require((receipt["case"], receipt["arm"]) == (name, arm), "changed schedule")
    invocation = receipt["result"]
    require(invocation["exit"] == 0 and not invocation["stderr"], "worker process failed")
    return json.loads(invocation["stdout"])


def check(row, request, info, costs, short, method):
    search, table = row["search"], row["tables"]
    peak = search["peak_records"]
    require(all(row[k] == request[k] for k in
                ("retire", "support", "positions", "projection", "reuse", "policy"))
            and row["schema"] == "fiber-reach-v2" and not row["defer"], "settings changed")
    require(0 <= peak <= request["records"], "record limit exceeded")
    if short:
        require(row["failure"] == "query-Budget" and "mass" not in row, "incomplete refusal")
        require(search["starts"] in ([1, 0], [1, 1]) and
                all(0 <= n <= limit for n, limit in
                    zip(search["events"], search["starts"], strict=True)), "invalid work prefix")
        return
    require("failure" not in row and row["mass"] == str(info["mass"]), "different answer")
    require(peak == request["records"] == costs["peak"] and
            table["peak_bytes"] == costs["bytes"] and
            table["peak_capacity_bytes"] == costs["capacity_low"] == costs["capacity_high"],
            "unexpected record or table price")
    require(search["events"] == [info["forward"], info["reverse"]] == search["starts"] == [1, 1] and
            search["rounds"] == search["pairs"] == 1 and search["diagonal"] == "0"
            and search["reuse"] == search["meetings"] == 0, "traversal drift")
    ends = 2 * int(not info["mass"])
    require(search["ends"] == ends and row["residual"] ==
            dict(expired_hits=2-ends, prepaid_pairs=0, releases=[1, 0, 0], skipped_hits=0),
            "unexpected delivery or settlement")
    first = info["canonical"] + info["exceptions"]
    expected = 0 if method in ("baseline", "leader") else first
    require(table["inserted"] == expected and not table["decreased"]
            and not table["payment_probes"], "unexpected map changes")


def verify(archive):
    if archive == RECEIPTS:
        require(digest(archive.read_bytes()) == CHECKSUM, "receipt digest")
    with gzip.open(archive) as stream:
        rows = [json.loads(line) for line in stream]
    packets = iter(rows)
    require(next(packets) == dict(binary=WORKER, plan=CONTROL, schema="role-supplement-v1"),
            "registration mismatch")
    spec = registration()
    summary = {}
    for name, case in spec["cases"].items():
        sizes = {}
        for arm in ("role", "joint"):
            receipt = next(packets)
            build = output(receipt, name, arm)
            require(len(receipt["image"]) == 64 and build["engine"] == arm + "-fibers"
                    and build["input_rows"] == len(case["triples"]), "different build")
            sizes[arm] = build["size"]
        work, counts = {}, Counter()
        for arm, method, offset, request, info, costs in schedule(case):
            receipt = next(packets)
            row = output(receipt, name, arm)
            require(receipt["request"] == request and row["arm"] == arm + "-fibers"
                    and row["size"] == sizes[arm], "different request or size")
            check(row, request, info, costs, offset != 0, method)
            if offset == 0:
                profile = dict(row["search"])
                del profile["peak_records"]
                key = arm, request["projection"]
                require(work.setdefault(key, profile) == profile, "physical work changed")
                counts["correct"] += 1
                counts["predicted_alias_returns"] += info["aliases"]
            else:
                counts["refused"] += 1
                counts["refused_before_reverse"] += int(row["search"]["starts"] == [1, 0])
        require(len(work) == 12 and counts["correct"] == counts["refused"] == 168,
                "incomplete graph")
        summary[name] = dict(counts)
    require(next(packets, None) is None and len(rows) == 1 + 8 + spec["attempts"],
            "wrong attempt count")
    return summary


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path, help="fresh run with this binary")
    parser.add_argument("archive", type=Path, nargs="?", default=RECEIPTS)
    args = parser.parse_args()
    if args.collect:
        collect(args.collect.resolve(), args.archive)
    print(json.dumps(verify(args.archive), indent=2, sort_keys=True))
