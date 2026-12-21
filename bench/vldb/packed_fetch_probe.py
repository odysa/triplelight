"""Verify grouped-read policies with isolated Rust binaries and an exhaustive interval oracle."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
MODULE = Path("crates/triplelight-storage/src/disk_index/reader/fetch.rs")
PRIMARY = "ed33705aefcbf06dd5332fd5cf146186be2130e9"
CONTROL = "1c93e5a9246dc14bd2cd97b393ff74e4d0bd32b213a0d53f7037d27e2e7ee8e1"
CAP = 256 << 10
MAX = (1 << 64) - 1


def require(test, reason):
    if not test:
        raise ValueError(reason)


def positions(widths, gaps, high):
    start = MAX - sum(widths) - sum(gaps) if high else 24
    items = []
    for width, gap in zip(widths, (*gaps, 0), strict=True):
        items.append((start, width))
        start += width + gap
    return items


def cases():
    for gaps in product((0, 1, 27, 256, 4096), repeat=3):
        yield positions([27, 37, 61, 91], gaps, True)
    for delta in (-1, 0, 1):
        for high in (False, True):
            yield positions([CAP // 4] * 3 + [CAP // 4 + delta, 12, 12], [0, 0, 0, 0, 0], high)
    rng = Random(518)
    for _ in range(128):
        n = rng.randrange(2, 49)
        widths = rng.choices((27, 91, 283, 411, 6171), k=n)
        gaps = rng.choices((0, 0, 0, 27, 64, 160, 417, 4096, 4097, CAP, 2**32 + 1), k=n - 1)
        yield positions(widths, gaps, rng.randrange(2))
    yield positions([283] * 2048, [0] * 2047, True)
    yield positions([283] * 2048, [0, 283] * 1023 + [0], False)


def optimal(frames, price):
    """Enumerate every possible last call and prefer the latest tied start."""
    best = [(0, 0, 0)]
    for j, (offset, width) in enumerate(frames):
        end = offset + width
        options = []
        for i in range(j, -1, -1):
            span = end - frames[i][0]
            if span > CAP:
                break
            value, calls, _ = best[i]
            options.append((value + span + price, calls + 1, -i))
        best.append(min(options))
    reads = []
    t = len(frames)
    while t:
        offset, width = frames[t - 1]
        t = -best[t][2]
        start = frames[t][0]
        reads.append((start, offset + width - start))
    return reads[::-1]


def expected(corpus, factor):
    for frames in corpus:
        n = len(frames)
        payload = sum(width for _, width in frames)
        exact = optimal(frames, 0)
        price = min(4096, (factor - 1) * payload // (len(exact) - 1)) if len(exact) > 1 else 0
        reads = optimal(frames, price) if price else exact
        total = sum(width for _, width in reads)
        require(payload <= total <= payload * factor, "price violates payload budget")
        plan = f"packed_fetch multiple={factor} requested={n} payload={payload} contiguous={len(exact)}"
        trace = f"{plan} calls={len(reads)} fetched={total} price={price}"
        yield trace, "ok " + encode(reads), (n, price, len(reads), total)


def encode(frames):
    return " ".join(f"{a} {b}" for a, b in frames)


def process(binary, method, mode, input_bytes):
    environment = {"TL_PACKED_TRACE": "1"}
    if method:
        environment["TL_PACKED_FETCH"] = method
    if mode:
        environment["TL_PACKED_FETCH_FRONTIER"] = mode
    result = subprocess.run([binary], env=environment, input=input_bytes, capture_output=True, timeout=120)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace"))
    return result.stdout.decode().splitlines(), result.stderr.decode().splitlines()


def check(binary, method, mode, inputs, oracle):
    answers, events = process(binary, method, mode, inputs)
    event = iter(events)
    totals = Counter()
    for i, (actual, (trace, want, data)) in enumerate(zip(answers, oracle, strict=True)):
        n, price, calls, amount = data
        stream = mode in ("stream", "compact") and not price
        slots = 0 if stream else min(n, price + 2) if mode else n
        width = 8 if mode == "compact" else 48
        if mode:
            expected_log = f"fetch_frontier slots={slots} candidate_bytes={width * slots}"
            require(next(event, None) == expected_log, f"reservation mismatch at {i} on {mode}")
        require(next(event, None) == trace and actual == want, f"group mismatch at {i} on {method} {mode}")
        totals.update(cases=1, requested=n, calls=calls, fetched=amount, zero_price=int(not price),
                      slots=slots, candidate_bytes=width * slots, retained_frames=0 if stream else n)
    require(next(event, None) is None, "trailing event")
    return dict(totals, calls_sha256=sha256("\n".join(answers).encode()).hexdigest())


def build(folder, source, label):
    driver = Path(__file__).with_suffix(".rs")
    (folder / "main.rs").write_bytes(driver.read_bytes())
    (folder / "fetch.rs").write_bytes(source)
    subprocess.run(["rustc", "+1.100.0", "--edition=2024", "-O", "-C", "codegen-units=1",
                    "main.rs", "-o", label], cwd=folder, check=True, timeout=120)
    return folder / label


def run(folder, base):
    require(sha256(base).hexdigest() == CONTROL, "unpinned original fetch module")
    current = (ROOT / MODULE).read_bytes()
    baseline = build(folder, base, "original")
    updated = build(folder, current, "updated")
    corpus = list(cases())
    inputs = "\n".join(map(encode, corpus)).encode()
    result = dict(control_sha256=CONTROL, source_sha256=sha256(current).hexdigest(),
                  inputs_sha256=sha256(inputs).hexdigest(), policies={})
    for method, factor in (("exact", 1), ("twice", 2), ("quad", 4)):
        oracle = list(expected(corpus, factor))
        rows = {"baseline": check(baseline, method, None, inputs, oracle)}
        for mode in (None, "bounded", "stream", "compact"):
            rows[mode or "unchanged"] = check(updated, method, mode, inputs, oracle)
        result["policies"][method] = rows

    refusals = Counter()
    for method, mode in ((None, "compact"), ("unknown", "compact"), ("exact", "unknown")):
        answers, events = process(updated, method, mode, inputs)
        require(answers == ["declined"] * len(corpus) and not events, "unknown option grouped reads")
        refusals["configuration"] += len(answers)
    bad = [[(0, 1)], [(MAX, 1), (0, 1)], [(0, 5), (3, 1)], [(0, 1), (1, CAP + 1)],
           positions([27] * 2049, [0] * 2048, False)]
    for mode in (None, "bounded", "stream", "compact"):
        answers, events = process(updated, "exact", mode, "\n".join(map(encode, bad)).encode())
        require(answers == ["declined"] * len(bad) and not events, "unsafe request grouped reads")
        refusals["request"] += len(answers)
    result["declines"] = refusals
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, help="local copy of the pinned original module")
    args = parser.parse_args()
    original = args.original.read_bytes() if args.original else subprocess.check_output(
        ["git", "show", f"{PRIMARY}:{MODULE}"], cwd=ROOT)
    with TemporaryDirectory() as scratch:
        print(json.dumps(run(Path(scratch).resolve(), original), indent=2, sort_keys=True))
