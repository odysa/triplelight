"""Replay the offline conversion and audit in separate processes."""

from pathlib import Path
from struct import unpack
import hashlib
import os
import resource
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
from audit import LIMIT, MAX, ORDERS, load, sha
from ledger import MIB, read, save, parse, compare, report

AS_BYTES = 7680 * MIB


def bounded():
    if sys.platform == "linux":
        old, hard = resource.getrlimit(resource.RLIMIT_AS)
        ceiling = min(x for x in (old, hard, AS_BYTES) if x != resource.RLIM_INFINITY)
        resource.setrlimit(resource.RLIMIT_AS, (ceiling, hard))


def rss(usage):
    return usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def launch(args, folder, phase, consumer=None):
    error = folder / (phase + ".err")
    target = subprocess.PIPE if consumer else (folder / "frames.tsv").open("xb")
    try:
        with (
            error.open("xb") as err,
            subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=target,
                stderr=err,
                preexec_fn=bounded,
                bufsize=MIB,
            ) as cmd,
        ):
            try:
                data = consumer(cmd.stdout) if consumer else None
            finally:
                if cmd.stdout is not None:
                    cmd.stdout.close()
                pid, status, usage = os.wait4(cmd.pid, 0)
                cmd.returncode = os.waitstatus_to_exitcode(status)
                assert pid == cmd.pid
                rec = dict(
                    exit=cmd.returncode,
                    rss_bytes=rss(usage),
                    system=sys.platform,
                )
                save(folder / (phase + ".json"), rec)
        assert rec["exit"] == 0 and error.stat().st_size == 0, error
        assert rec["rss_bytes"] <= AS_BYTES
        return data
    finally:
        if consumer is None:
            target.close()


def collect(pipe, folder, rows, expected):
    # The 24-byte framing prefixes are never included in either order's digest.
    totals = {name: hashlib.sha256() for name in ORDERS}
    buf = memoryview(bytearray(2 * MIB))
    count = 0
    with (folder / "streams.tsv").open("x") as out:
        out.write("i\tp\tn\tPSO\tPOS\n")
        for i, row in enumerate(rows):
            p, n = row["p"], row["n"]
            one = []
            for role, order in enumerate(ORDERS):
                assert unpack("<3Q", read(pipe, 24)) == (p, n, role)
                remain = 24 * n
                h = hashlib.sha256()
                while remain:
                    got = pipe.readinto(buf[: min(remain, len(buf))])
                    assert got, "short digest stream"
                    totals[order].update(buf[:got])
                    h.update(buf[:got])
                    remain -= got
                one.append(h.hexdigest())
            count += n
            out.write(f"{i}\t{p}\t{n}\t{one[0]}\t{one[1]}\n")
            if n >= 1 << 20 or i % 256 == 0:
                out.flush()
        assert not pipe.read(1), "trailing order payload"
    sums = {name: h.hexdigest() for name, h in totals.items()}
    assert len(rows) == expected["predicates"] and count == expected["rows"]
    save(
        folder / "orders.json",
        dict(predicates=len(rows), rows=count, bytes_per_order=24 * count, **sums),
    )
    for name, digest in sums.items():
        assert digest == expected[name], (name, digest, expected[name])
    return sums


def trial(build, source, out, expected, *, pins=None, max_rows=MAX, mib=LIMIT):
    assert sys.platform in ("linux", "darwin") and 161 <= mib <= LIMIT
    assert 0 <= max_rows <= MAX
    exe = build / "census"
    out.mkdir()
    assert source.is_file() and source.stat().st_size == expected["bytes"]
    assert shutil.disk_usage(out).free > expected["bytes"] + 96 * MIB, (
        "insufficient disk for worst case"
    )
    registration = {
        "source": expected,
        "max_rows": max_rows,
        "mib": mib,
        "child_as_limit": AS_BYTES if sys.platform == "linux" else None,
        "binary": sha(exe),
        "toolchain": sha(build / "toolchain.txt"),
        "manifest": sha(audit.HERE / "SHA256SUMS"),
    }
    save(out / "registration.json", registration)
    assert sha(source) == expected["image"], "wrong source"
    held = out / "image.held"
    launch([exe, "encode", source, held, str(max_rows), str(mib)], out, "encode")
    rows = parse(out / "frames.tsv", max_rows, mib)
    assert len(rows) == expected["predicates"]
    assert sum(r["n"] for r in rows) == expected["rows"]
    left, right = compare(source, held, rows, out / "packets.tsv")
    assert left == expected["image"], "source changed"
    storage = report(rows, source.stat().st_size, held.stat().st_size)
    save(out / "storage.json", storage)

    # Require exact frame decisions and output bytes before reopening.
    results = {f: sha(out / f) for f in ("frames.tsv", "packets.tsv", "storage.json")}
    results["image.held"] = right
    save(out / "encoded.json", results)
    if pins is not None:
        for name, value in results.items():
            assert value == pins[name], (name, value)
    assert registration["binary"] == sha(exe)
    launch(
        [exe, "emit", held, "both", str(mib)],
        out,
        "emit",
        lambda pipe: collect(pipe, out, rows, expected),
    )
    assert sha(held) == right, "image changed"
    assert registration["binary"] == sha(exe)
    for name in ("streams.tsv", "orders.json"):
        results[name] = sha(out / name)
    if pins is not None:
        assert results == pins, results
    caller = rss(resource.getrusage(resource.RUSAGE_SELF))
    envelope = caller + max(
        load(out / "encode.json")["rss_bytes"],
        load(out / "emit.json")["rss_bytes"],
    )
    assert envelope <= 8 * 1024 * MIB
    save(
        out / "verified.json",
        dict(
            hashes=results,
            combined_rss_upper_bytes=envelope,
            host_rss_bytes=caller,
            registration=sha(out / "registration.json"),
            historical_commitment=audit.SEAL
            if pins is not None and expected == audit.SOURCE
            else None,
        ),
    )
    return results


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: replay.py BUILD STOCK.seg NEW_RESULTS")
    build, stock, results = [Path(x).absolute() for x in sys.argv[1:]]
    pins = audit.check()
    trial(build, stock, results, audit.SOURCE, pins=pins)
    print(
        f"Verified TLHELD01, {audit.SIZE} bytes, {24 * audit.SOURCE['rows']} bytes per order."
    )
