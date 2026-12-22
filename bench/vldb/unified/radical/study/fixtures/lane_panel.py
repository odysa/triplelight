"""Predeclared interval profiles. Audit selected images and every refusal."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from struct import pack
import subprocess
import tempfile

from lane_oracle import chunks, encode, inverse, options, optimum, prices

ARMS = [s+"-"+d for s in ("raw", "aligned", "variable")
        for d in ("posting", "subject", "mixed", "dual")]+["single", "all"]


def lanes(*spec):
    p = []
    for w, period in spec:
        n = w*period
        offset = len(p)
        p.extend(offset+(x+w) % n for x in range(n))
    return p


def inputs():
    yield "empty", [], Counter(), Counter(), [0]
    yield "singleton", [0], Counter({(0, 0): 1}), Counter({(0, 1): 9}), [0, 4]
    p = lanes((64, 16))
    for swap in (False, True):
        train = Counter({(lane, int(lane < 32)): 20 for lane in range(64)})
        later = Counter({(lane+64, int((lane < 32) != swap)): 20 for lane in range(64)})
        yield "equal-swap" if swap else "equal", p, train, later, (
            [136] if swap else [63, 127, 128, 136])
    p = lanes((4, 33), (7, 33), (9, 33), (11, 33))
    train = Counter({(60, 0): 100, (61, 0): 100, (10, 1): 100, (11, 1): 100})
    later = Counter({(56, 0): 100, (57, 0): 100, (14, 1): 100, (15, 1): 100})
    yield "partial", p, train, later, [1355, 1356, 1631, 1632, 1776]
    yield "partial-swap", p, train, Counter({
        (12, 1): 100, (13, 1): 100, (58, 0): 100, (59, 0): 100}), [1632]
    yield "partial-other", p, train, Counter({
        (132+14*7, 0): 200, (132+3*7, 1): 200}), [1632]
    rng = Random(0x379F7A12)
    for name, p in [("shift", lanes((1, 257))), ("random", rng.sample(range(129), 129)),
                    ("marked", lanes((2, 17), (15, 3), (53, 1), (4, 33)))]:
        pairs = [(x, d) for x in range(len(p)) for d in range(2)]
        rng.shuffle(pairs)
        forecast = Counter({x: 1+rng.randrange(5) for x in pairs[::2]})
        later = Counter({x: 1+rng.randrange(5) for x in pairs[1::2]})
        yield name, p, forecast, later, [6*len(p), 10*len(p)]


def sha(data):
    return sha256(data).hexdigest()


def report(text):
    fields = {}
    for key in text.split():
        k, v = key.split("=")
        assert k not in fields
        fields[k] = int(v) if v.isdecimal() else v
    return fields


def raw_inputs(p, train):
    return pack(f"<{len(p)}I", *p), b"".join(
        pack("<II", train[i, 0], train[i, 1]) for i in range(len(p)))


def query_bytes(p, future):
    reverse = inverse(p)
    return b"".join(pack("<IIB", x, (p, reverse)[d][x], d)*count
                    for (x, d), count in future.items())


def launch(worker, ids, data, trace):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        p, mass, image = (root/name for name in ("p", "mass", "image"))
        p.write_bytes(data[0])
        mass.write_bytes(data[1])
        cmd = [worker, p, mass, image, str(ids["cap"]), ids["mode"]]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.PIPE) as process:
            lines = []
            while line := process.stdout.readline():
                lines.append(line)
                if line.startswith(b"ready="):
                    break
            ready = lines and lines[-1] == b"ready=yes\n"
            out, err = process.communicate(trace if ready else b"", timeout=20)
            result = dict(ids, stdout=(b"".join(lines)+out).decode(), stderr=err.decode(),
                          exit=process.returncode, sha256=sha(Path(worker).read_bytes()))
        if image.exists():
            payload = image.read_bytes()
            result["image_sha256"] = sha(payload)
            result["length"] = len(payload)
            if ready:
                fields = report(result["stdout"])
                count = 0 if fields["width"] else 8*chunks(fields["slots"])
                result["boundaries"] = hex(int.from_bytes(payload[32:32+count], "little"))
                count = 8*chunks(fields["representatives"]) if fields["decoder"] == "Mixed" else 0
                result["directions"] = hex(int.from_bytes(payload[len(payload)-count:], "little"))
        return result


def verify(record, ids, expected, p, train, later):
    assert all(record[k] == v for k, v in ids.items())
    assert record["exit"] == 0 and not record["stderr"], record
    info = report(record["stdout"])
    assert info["ready"] == ("yes" if expected else "no"), (ids, expected, info)
    if expected is None:
        assert "image_sha256" not in record
        return None
    score, size, decoder, width = expected
    assert info["decoder"] == ("Posting", "Subject", "Mixed", "Dual")[decoder]
    assert info["width"] == -width and info["resident"] == size and info["forecast"] == score
    assert info["header"] == 32 and record["length"] == size+32
    binary, flipped = encode(p, info, int(record["boundaries"], 16), int(record["directions"], 16))
    assert sha(binary) == record["image_sha256"]
    for histogram, total in [(train, score), (later, info["forward_reads"]+info["backward_reads"]),
                             (Counter({(x,d): 1 for x in range(len(p)) for d in range(2)}),
                              info["verification_reads"])]:
        _, bill = prices(p, histogram, flipped)
        directory = 0 if width else 20*sum(histogram.values())
        assert bill[info["decoder"]]+directory == total
    for role, key in enumerate(("forward", "backward")):
        only = Counter({item: count for item, count in later.items() if item[1] == role})
        assert sum(only.values()) == info[key]
        _, bill = prices(p, only, flipped)
        directory = 0 if width else 20*sum(only.values())
        assert bill[info["decoder"]]+directory == info[key+"_reads"]
    return info


def describe(case, cap, rows):
    def entry(name):
        r = rows[name]
        if not r:
            return "-"
        return f"{r['decoder'][0]}:{r['width']}:{r['resident']}:{r['forward_reads']+r['backward_reads']}"
    controls = [rows[key] for key in rows if key.endswith(("posting", "subject")) and rows[key]]
    if controls:
        best = min(item["forward_reads"]+item["backward_reads"] for item in controls)
    else:
        best = "-"
    print(case, cap, sum(v is not None for v in rows.values()), best,
          entry("variable-mixed"), entry("single"), entry("all"))


def run(path, worker):
    trials = complete = 0
    binaries = set()
    with path.open("x" if worker else "r", encoding="utf-8") as ledger:
        print("case cap complete uniform variable-mixed single all")
        for name, p, train, later, caps in inputs():
            assert not set(train) & set(later)
            frontier = list(options(p, train))
            data, trace = raw_inputs(p, train), query_bytes(p, later)
            for cap in caps:
                rows = {}
                for mode in ARMS:
                    ids = dict(case=name, cap=cap, mode=mode, permutation=sha(data[0]),
                               forecast=sha(data[1]), trace=sha(trace))
                    if worker:
                        record = launch(worker, ids, data, trace)
                        ledger.write(json.dumps(record, sort_keys=True, separators=(",", ":"))+"\n")
                        ledger.flush()
                    else:
                        record = json.loads(next(ledger))
                    binaries.add(record["sha256"])
                    rows[mode] = verify(record, ids, optimum(frontier, mode, cap), p, train, later)
                    trials += 1
                    complete += rows[mode] is not None
                describe(name, cap, rows)
        if not worker:
            assert ledger.read() == ""
    assert len(binaries) == 1
    print("trials", trials, "completed", complete, "refused", trials-complete)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--worker", type=Path)
    args = parser.parse_args()
    run(args.ledger, args.worker)
