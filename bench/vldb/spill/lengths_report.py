"""Verify logical growth, file summary endpoints and public SPARQL results."""
import argparse
import csv
import io
import json
from pathlib import Path

from . import lengths as joins, lengths_words as words
from .certified_report import check as check_prior
from .packed import ROOT
from .staged import staged_peak

PUBLIC = ("codec", "dense", "ids", "expected", "valid")
LAYOUT = ("file_word", "rank_state", "spill_struct", "plain_writer", "residual_writer", "rank_writer")
CAPTURES = {"joins": ("length-check ", (*joins.HEADER, "valid"), 86),
            "words": ("length-word ", words.HEADER, 192),
            "public": ("length-sparql ", PUBLIC, 12),
            "layout": ("length-layout ", LAYOUT, 1)}


CAPTURES["initial"] = ("length-initial ", (*joins.HEADER, "valid"), 86)


def extract(text, source):
    marker, header, count = CAPTURES[source]
    rows = [line.split(marker, 1)[1].split() for line in text.splitlines() if marker in line]
    if source == "initial":
        # Only the two new exact-length cases changed after the fixture
        # error. Replay their six calls and retain the shared 80 cases.
        same = [line.split("length-check ", 1)[1].split() for line in text.splitlines()
                if "length-check " in line]
        rows = [r for r in same if r[:1] != ["exact"]]+rows
    if len(rows) != count or any(len(r) != len(header) for r in rows):
        raise ValueError(f"missing or malformed {source} capture")
    return "\n".join("\t".join(row) for row in [header, *rows])


def read(text, source):
    _, expected, count = CAPTURES[source]
    rows = list(csv.reader(io.StringIO(text), delimiter="\t"))
    if len(rows) != count+1 or tuple(rows[0]) != expected:
        raise ValueError("missing row or wrong columns")
    return rows[1:]


def verify_joins(text):
    cells = {}
    for record, row in zip(read(text, "joins"), joins.forecast(), strict=True):
        if record != [*map(str, row), "1"]:
            raise ValueError(f"wrong growth result for {row[:5]}")
        cells.setdefault(row[:4], {})[row[4]] = dict(zip(joins.HEADER, row, strict=True))
        if row[4] == "dense":
            for key, value in cells[row[:4]]["bits"].items():
                if key != "mode" and cells[row[:4]]["dense"][key] != value:
                    raise ValueError("representations disagree")
    return cells


def verify_initial(text):
    mismatches = []
    for record, row in zip(read(text, "initial"), joins.forecast(), strict=True):
        if row[:4] == ("exact", 185, 514, 0) and row[4] != "smaller":
            mismatches.append(row[:5])
            # In the old input the 515th hit forced an impossible move
            # in the first file. Only that file's index had been opened.
            row = (*row[:5], "limit", 0, 63011, 15352, 15352, 1, 12384, 63011, 1, 0, 3976)
        if record != [*map(str, row), "1"]:
            raise ValueError(f"wrong original receipt {row[:5]}")
    return mismatches


def decode(arm, word):
    if not 0 <= word < words.WORD:
        raise ValueError("word out of range")
    if arm == "bits":
        if word >= 7 << 61:
            return word-(7 << 61)+1, None
        extra, n = divmod(word, 1 << 31)
    else:
        base = words.cardinality(words.DENSE)
        if word >= base:
            return word-base+1, None
        # Independent binary search. The worker inverts a quadratic.
        lo, hi = 0, words.DENSE
        while lo < hi:
            mid = (lo+hi)//2
            if words.cardinality(mid) > word:
                hi = mid
            else:
                lo = mid+1
        n = lo
        extra = word-(words.cardinality(n-1) if n else 0)
    return n, extra+words.minimum(n)


def verify_words(text):
    exact = {arm: 0 for arm in joins.MODES}
    for record, row in zip(read(text, "words"), words.forecast(), strict=True):
        if record != list(map(str, row)):
            raise ValueError(f"wrong label or transition at {row[:3]}")
        arm, n, _, lanes, label, _, observed, successor = row
        cap = words.BITS if arm == "bits" else words.DENSE
        if decode(arm, label) != (n, None if observed == "plain" else lanes):
            raise ValueError("decoder disagreement")
        if successor != "invalid" and decode(arm, successor) != (n+1, lanes+8 if n < cap else None):
            raise ValueError("successor disagreement")
        exact[arm] += n <= cap
    return exact


def verify_public(text):
    expected = [[str(codec), dense, ids, "192", "true"] for codec in range(3)
                for dense in ("false", "true") for ids in ("false", "true")]
    if read(text, "public") != expected:
        raise ValueError("missing or wrong typed SPARQL result")
    return len(expected)


def verify_layout(text):
    result = dict(zip(LAYOUT, map(int, read(text, "layout")[0]), strict=True))
    if result["file_word"] != 8 or result["rank_state"] != 4:
        raise ValueError("unexpected word or rank writer")
    if min(result.values()) <= 0 or result["residual_writer"] != result["plain_writer"]:
        raise ValueError("unexpected layout")
    return result


def paired(cells):
    a = cells["exact", 185, 514, 0]
    b = cells["exact", 185, 513, 23]
    if {row["spill"] for c in (a, b) for row in c.values()} != {15352}:
        raise ValueError("total bytes changed")
    if a["bits"]["rows"] != 514 or b["smaller"]["rows"] != 536:
        raise ValueError("individual witnesses failed")
    possible = range(512, 38086//72+1)
    first = [n for n in possible if n >= 514 or staged_peak(n, 514) <= 38086]
    second = [n for n in possible if (n >= 513 or staged_peak(n, 513) <= 38086)
              and staged_peak(n, 536) <= 50377]
    if not first or not second or set(first) & set(second):
        raise ValueError("a common capacity survives")
    return dict(early=first, late=second, per_file_bytes=[3976, 3976, 1480, 5920])


def results():
    cells = verify_joins((ROOT / "lengths.tsv").read_text())
    prior = check_prior((ROOT / "certified.tsv").read_text(), (ROOT / "staged.tsv").read_text())
    cohort = {("wide", 412, a, b) for a, b in joins.DEMANDS}
    counts = {}
    for name, keys in (("original", cohort), ("boundaries", set(prior)-cohort)):
        before = {k for k in keys if prior[k]["certified"]["status"] == "ok"}
        after = {k for k in keys if cells[k]["bits"]["status"] == "ok"}
        counts[name] = dict(count_only=len(before), lengths=len(after),
                            lost=sorted(before-after), gained=sorted(after-before),
                            failed=sorted(keys-after),
                            peak_changes_on_common_successes=sum(
                                prior[k]["certified"]["peak"] != cells[k]["bits"]["peak"]
                                for k in before & after))
    used = words.cardinality(words.DENSE)
    return dict(cohorts=counts, exact_lengths=paired(cells),
                initial_mismatches=verify_initial((ROOT / "lengths-initial.tsv").read_text()),
                maximums=dict(bits=words.BITS, dense=words.DENSE, no_fallback=words.optimum(0),
                              dense_labels=used, unused=words.WORD-words.MAXIMUM-used,
                              shortfall_even_without_small_fallbacks=(
                                  words.cardinality(words.DENSE+1)+words.MAXIMUM-words.DENSE-1-words.WORD)),
                exact_word_checks=verify_words((ROOT / "lengths-words.tsv").read_text()),
                public=verify_public((ROOT / "lengths-public.tsv").read_text()),
                layout=verify_layout((ROOT / "lengths-layout.tsv").read_text()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path)
    parser.add_argument("--source", choices=CAPTURES, default="joins")
    args = parser.parse_args()
    print(extract(args.extract.read_text(), args.source) if args.extract else json.dumps(results(), indent=2, sort_keys=True))
