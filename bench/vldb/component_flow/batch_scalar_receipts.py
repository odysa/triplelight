"""Keep the earlier capacity census and both directions of the new trials."""

import argparse
import gzip
import hashlib
import json
from itertools import islice
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .batch_padding import width
from .batch_receipts import ROOT, check, compare, encode, total
from .batch_scalar import TARGET, checks
from .batch_scalar_cases import scans
from .batch_sponsor import theorem
from .batch_sponsor_receipts import replay as previous
from .validate import prove

TRACE = "batch-scalar.jsonl.gz"
SUMMARY = "batch-scalar-summary.json"
PREVIOUS = "1db8696700e7379276f5edab22f9932ead406ab562ce0eadda41099b7b73cef9"


def generate():
    for h in range(1, 17):
        for k in range(1, 17):
            for d in range(1, h + 1):
                key = h, k, d
                _, _, low, high, _ = width(*key)
                if theorem(*key):
                    low = high
                yield encode(("price", key, (low, high)))
                if low == high:
                    continue
                if k == 2:
                    prove(h == d + 3 and h >= 6 and low == TARGET, "wrong regime")
                    for row in checks(h, d):
                        yield encode(row)
                else:
                    prove(key == (4, 3, 2), "unknown residual")
                for row in scans(*key):
                    yield encode(row)


def prior_prefix():
    with gzip.open(ROOT / "batch-scalar-incomplete.jsonl.gz", "rb") as fh:
        partial = fh.read()
    received = hashlib.sha256(partial).hexdigest()
    prove(received == "4a282dafa92ad41eae9f9439200db1e9293f22b6a8ae07f0f72aa6b9d94baccd", "partial digest")
    prove(partial == b"".join(islice(generate(), 271)), "changed prefix")
    return received


def summarize(lines):
    prior = previous(full=False)
    prove(prior["ordered_sha256"] == PREVIOUS, "prior digest")
    unresolved = {
        key: Fraction(gap)
        for gap, keys in prior["open_bound_differences"].items()
        for key in keys
    }
    checks, counts, status = Counter(), Counter(), Counter()
    digest = hashlib.sha256()
    effects, strict, limits = {}, [], {}
    for line in lines:
        digest.update(line)
        arm, key, row = json.loads(line)
        label = "/".join(map(str, key[:3]))
        counts[arm] += 1
        if arm == "price":
            low, high = map(Fraction, row)
            prove(high - low == unresolved.pop(label, 0), "bound drift")
            status["prior" if low == high else "open" if key[1] != 2 else "new"] += 1
        elif arm in ("before", "cross"):
            checks["bills"] += row[0]
            limits[arm] = max(limits.get(arm, 0), Fraction(row[1]))
        elif arm == "lower":
            prove(Fraction(row[0]) == TARGET, "shifted bound")
            checks["replies"] += row[1]
        elif arm in ("separated", "coupled", "shift", "forced"):
            target, ref, aligned, old, observed, forced = row
            prove((forced is not None) == (arm == "forced"), "missing forced control")
            checks["direct_bills"] += 3 + int(aligned is not None) + int(forced is not None)
            if aligned:
                checks["optimal" if total(ref) == total(aligned) else "costlier"] += 1
            compare(effects, f"k{key[1]}/{arm}/{key[-1]}", total(observed), total(old))
            if total(observed) > Fraction(target) * total(ref):
                strict.append(dict(key=key, arm=arm, actual=total(observed), optimum=total(ref)))
        else:
            raise ValueError("unknown record type")
    prove(not unresolved, "missing prior price")
    prove(strict and all(v["key"][:3] == [4, 3, 2] for v in strict), "wrong adverse set")
    return dict(
        schema=1,
        ordered_sha256=digest.hexdigest(),
        previous=PREVIOUS,
        retained_prefix=prior_prefix(),
        records=counts,
        checks=checks,
        minimax=status,
        largest=limits,
        scalar_vs_saturation=effects,
        failed_extrapolations=strict,
    )


def replay(root=ROOT, full=True):
    with gzip.open(root / TRACE, "rb") as fh:
        report = summarize(check(fh, generate()) if full else fh)
    prove((root / SUMMARY).read_bytes() == encode(report, False), "different scalar summary")
    return report


def publish(root):
    root.mkdir(mode=0o700)
    with (root / TRACE).open("xb") as fh:
        with gzip.GzipFile(fileobj=fh, mode="wb", filename="", mtime=0) as stream:
            for line in generate():
                stream.write(line)
    with gzip.open(root / TRACE, "rb") as fh:
        report = summarize(fh)
    (root / SUMMARY).write_bytes(encode(report, False))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "replay", "verify"))
    parser.add_argument("root", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "write":
        if not args.root:
            parser.error("choose a fresh output directory")
        summary = publish(args.root)
    else:
        summary = replay(args.root or ROOT, args.mode == "replay")
    print(summary["ordered_sha256"], dict(summary["records"]))
