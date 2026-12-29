"""Compare sealed predictions against the complete registered counters.tsv, without refitting."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from forecast import ARMS, CAPS, FIELDS, KEYS, METRICS, ROOT, check, contrasts

PIN = "0585513b8e1ea7a740a950ef2a4bb07d7c5b7d2a61f69f53bed64c226175bfe7"
PHASES = ("before", "after")
DIAGNOSTIC = ("phase", "panel", "role", "metric", "cache_mb", *ARMS)
HEADER = ("cache_mb", "phase", "panel", "role", "metric", *FIELDS, "differs_from_other_sweep")


def split(data, header, size):
    check(len(data) <= 262144 and data.endswith(b"\n"), "size or framing")
    lines = data[:-1].decode("ascii").split("\n")
    check(len(lines) == size+1 and lines[0] == "\t".join(header), "coverage or header")
    for line in lines[1:]:
        row = line.split("\t")
        check(len(row) == len(header), "column count")
        yield row


def integers(raw):
    nums = tuple(map(int, raw))
    check(list(map(str, nums)) == raw and all(0 <= n < 2**65 for n in nums[:4]), "counters")
    check(contrasts(nums[:4]) == nums[4:10], "bad factorial contrasts")
    return nums


def frozen():
    data = (ROOT / "predictions.tsv").read_bytes()
    check(sha256(data).hexdigest() == PIN, "wrong forecast")
    return {tuple(row[:4]): integers(row[4:]) for row in split(data, KEYS+FIELDS, 180)}


def parse(data, expected):
    actual = {}
    for row in split(data, HEADER, 450):
        cap, phase, panel, role, metric = row[:5]
        key = (cap, phase, panel, role, metric)
        check(phase in PHASES and metric in METRICS+("pso_bytes",)
              and (cap, panel, role, METRICS[0]) in expected and key not in actual, "bad cell")
        actual[key] = integers(row[5:])
    for (cap, phase, panel, role, metric), observed in actual.items():
        other = "after" if phase == "before" else "before"
        peer = actual[cap, other, panel, role, metric]
        check(observed[-1] == int(observed[:4] != peer[:4]), "bad sweep flag")
        if role == "prior_target":
            parts = [actual[cap, phase, panel, r, metric][:4] for r in ("prior", "target")]
            check(observed[:4] == tuple(map(sum, zip(*parts, strict=True))), "bad combined counts")
        else:
            check(max(observed[:4]) < 2**64, "raw counter overflow")
    return actual


def one_capacity(data, expected, mib):
    # Individual audited diagnostic sweeps contain no prior_target sums.
    actual = {}
    check(mib in CAPS, "capacity")
    for row in split(data, DIAGNOSTIC, 120):
        phase, panel, role, metric, cap = row[:5]
        key = (cap, phase, panel, role, metric)
        check(phase in PHASES and metric in METRICS+("pso_bytes",) and cap == str(mib)
              and role != "prior_target" and (cap, panel, role, METRICS[0]) in expected
              and key not in actual, "bad diagnostic")
        nums = tuple(map(int, row[5:]))
        check(list(map(str, nums)) == row[5:] and all(0 <= n < 2**64 for n in nums), "counters")
        actual[key] = nums + contrasts(nums)
    return actual


def score(data, mib=None):
    expected = frozen()
    if mib is None:
        actual = {key: row[:-1] for key, row in parse(data, expected).items()}
    else:
        actual = one_capacity(data, expected, mib)
    errors = []
    stats = defaultdict(lambda: dict(cells=0, exact=0, sign_equal=0, sum_abs=0, max_abs=0))
    for (cap, phase, panel, role, metric), observed in sorted(actual.items()):
        if metric == "pso_bytes":
            continue
        target = expected[cap, panel, role, metric]
        for field, pred, seen in zip(FIELDS, target, observed, strict=True):
            kind = ("sum" if role == "prior_target" else "raw") + (
                "_arm" if field in ARMS else "_contrast")
            part = stats[metric+"_"+kind]
            d = seen - pred
            part["cells"] += 1
            part["exact"] += int(d == 0)
            part["sign_equal"] += int((seen > 0)-(seen < 0) == (pred > 0)-(pred < 0))
            part["sum_abs"] += abs(d)
            part["max_abs"] = max(part["max_abs"], abs(d))
            if d:
                errors.append([cap, phase, panel, role, metric, field, pred, seen, d])
    return dict(predictions_sha256=PIN, input_sha256=sha256(data).hexdigest(),
                coverage="capacity_join" if mib is None else f"diagnostics_only_{mib}",
                excluded_metric="pso_bytes", stats=dict(stats), n_errors=len(errors),
                columns=[*HEADER[:5], "field", "predicted", "observed", "observed_minus_predicted"],
                errors=errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("counters", type=Path)
    parser.add_argument("--sha256", required=True, help="digest of the audited input")
    parser.add_argument("--diagnostic-mib", type=int, choices=CAPS,
                        help="score one complete diagnostics.tsv instead of counters.tsv")
    args = parser.parse_args()
    p = args.counters
    check(p.is_file() and not p.is_symlink() and p.stat().st_size <= 262144, "input file")
    data = p.read_bytes()
    check(sha256(data).hexdigest() == args.sha256, "wrong evidence digest")
    print(json.dumps(score(data, args.diagnostic_mib), sort_keys=True, indent=2))
