"""Exhaust both fillings for every observed two-row, three-key candidate."""
from collections import Counter
import csv
from itertools import combinations, groupby, product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
DATA = HERE / "study" / "evidence"
sys.path.insert(0, str(HERE / "study"))
from witness import Check, need, triples

HEADER = "outer start word left106 left279 middle106 middle279 right106 right279".split()
PAIRS = tuple(combinations(range(3), 2))
ALL = tuple(a + b for a, b in product(PAIRS, repeat=2))
REFERENCE = json.loads((DATA / "witness.json").read_bytes())["ordered_joint"]


def classify(word, weights):
    """A row boundary at cut 2 is insufficient to identify cuts 1 and 3."""
    need(word in ALL and len(set(word)) == 3, "invalid two-row witness")
    margin = sorted(word)
    choices = [w for w in ALL if sorted(w) == margin]
    need(len(choices) == 2 and word in choices, "expected precisely two assignments")
    if len(set(weights)) == 1:
        return "uniform_mobile"

    def cuts(order):
        a = b = 0
        result = []
        for index in order:
            x, y = weights[index]
            a += x
            b += y
            result.append((a, b))
        return result

    left, right = map(cuts, choices)
    need(left[3] == right[3], "different endpoint")
    if left[1] != right[1]:
        return "mixed_mobile_different"
    if left == right:
        return "mixed_mobile_exact"
    need(left[0] != right[0] and left[2] != right[2], "unexpected displacement")
    return "mixed_mobile_displaced"


def check_file(path):
    previous, totals = (0, -4), Counter()
    with path.open(encoding="ascii") as source:
        rows = csv.reader(source, delimiter="\t")
        need(next(rows) == HEADER, "witness header")
        for row in rows:
            p, at, word, *values = row
            slot = int(at)
            need(p in REFERENCE and 0 <= slot <= REFERENCE[p]["slots"] - 4, "invalid slot")
            need(int(p) > previous[0] or int(p) == previous[0] and slot >= previous[1] + 4,
                 "unordered or overlapping cases")
            previous = int(p), slot
            need(len(values) == 6 and all(v.isdigit() and int(v) < 1 << 32 for v in values), "degrees")
            weights = tuple(zip(map(int, values[::2]), map(int, values[1::2]), strict=True))
            need(classify(tuple(map(int, word)), weights) == "mixed_mobile_displaced",
                 "no displacement")
            if not totals[p]:
                sample = REFERENCE[p]["witnesses"]["mixed_mobile_displaced"]
                need(slot == sample["start"] and list(map(int, word)) == sample["original"] and
                     list(map(list, weights)) == sample["weights"], "first independent witness changed")
            totals[p] += 1
    need(totals == {"106": 1, "279": 56}, "witness coverage")


class Collect(Check):
    """Cross-check the historical Python swap test by explicit enumeration."""

    def __init__(self, p, counts):
        super().__init__(p, counts)
        self.checked = Counter()
        self.cases = []

    def check_swap(self, a, b):
        super().check_swap(a, b)
        keys = sorted(set(a + b))
        if len(keys) != 3:
            return
        word = tuple(keys.index(x) for x in a + b)
        weights = tuple((self.counts[0][x], self.counts[1][x]) for x in keys)
        outcome = classify(word, weights)
        self.checked["tested"] += 1
        self.checked[outcome] += 1
        if outcome == "mixed_mobile_displaced":
            self.cases.append((self.p, self.slots, "".join(map(str, word)),
                               *(v for pair in weights for v in pair)))


def recover(path, out):
    frequencies = {106: Counter(), 279: Counter()}
    for _, p, o in triples(path):
        frequencies[p][o] += 1
    checks = {p: Collect(p, list(frequencies.values())) for p in frequencies}
    for (_, p), group in groupby(triples(path), lambda t: t[:2]):
        checks[p].row([o for _, _, o in group])
    with (DATA / "census.tsv").open(encoding="ascii") as src:
        rows = list(csv.DictReader(src, delimiter="\t"))
    cases = []
    for p, check in checks.items():
        table = {r["kind"]: r for r in rows
                 if int(r["outer"]) == p and r["profile"] == "both" and r["target"] == "4"}
        observed = check.verify(table)
        need(json.loads(json.dumps(observed)) == REFERENCE[str(p)], "historical witness receipt")
        need(check.checked == check.results, "direct enumeration disagrees")
        cases.extend(check.cases)
    with out.open("x", encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(cases)
    check_file(out)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("expected RAW NEW_TSV")
    recover(Path(sys.argv[1]), Path(sys.argv[2]))
