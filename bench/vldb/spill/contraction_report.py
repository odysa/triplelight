"""Verify each transaction, its refusal or commit, and all surviving answers."""
import argparse
import json
from pathlib import Path

from . import contraction as plan
from .lengths import HEADER as PRIOR
from .lengths_report import ROOT, verify_joins as verify_prior

SOURCES = {
    "joins": ("contract-check ", (*plan.HEADER, "valid"), 210),
    "public": ("contract-sparql ", ("codec", "ids", "rows", "valid"), 6),
    "grid": ("contract-grid ", ("states", "replacement", "denied", "interior"), 1),
}


def extract(text, source):
    marker, header, count = SOURCES[source]
    lines = [line.split(marker, 1)[1].split() for line in text.splitlines() if marker in line]
    if len(lines) != count or any(len(row) != len(header) for row in lines):
        raise ValueError(f"missing or malformed {source} capture")
    return "\n".join("\t".join(row) for row in [header, *lines])


def read(text, source):
    rows = [line.split("\t") for line in text.splitlines()]
    _, header, count = SOURCES[source]
    if len(rows) != count+1 or tuple(rows[0]) != header:
        raise ValueError(f"wrong {source} shape")
    return rows[1:]


def verify_joins(text):
    cells = {}
    for observed, row in zip(read(text, "joins"), plan.forecast(), strict=True):
        if observed != [*map(str, row), "1"]:
            raise ValueError(f"wrong result at {row[:5]}")
        cell = cells.setdefault(row[:4], {})
        r = dict(zip(plan.HEADER, row, strict=True))
        cell[row[4]] = r
        if r["requested"] != r["committed"]+r["denied"]+r["failed"]:
            raise ValueError("unclassified request")
        if r["requested"]%48 or r["peak"] > plan.CAP:
            raise ValueError("header or byte limit")
        if r["status"] == "ok" and (r["rows"] != r["early"]+r["late"] or r["aborted"]):
            raise ValueError("partial result or aborted files")
        if row[4] == "contract" and cell["fixed"]["status"] == "ok" and r["status"] != "ok":
            raise ValueError("lost fixed completion")
        if row[4] in plan.FAULTS:
            for k in ("status", "rows", "spill", "aborted", "selected", "fallback", "retained"):
                if r[k] != cell["fixed"][k]:
                    raise ValueError(f"allocation failure changed {k}")
            if r["committed"] or r["requested"] != cell["contract"]["requested"]:
                raise ValueError("wrong attempted replacement")
    return cells


def verify_public(text):
    expected = [[str(codec), ids, "192", "true"] for codec in range(3) for ids in ("false","true")]
    if read(text, "public") != expected:
        raise ValueError("missing typed public answer")
    return len(expected)


def score(width, net, c):
    # Independent closed form at one capacity, no Rust planner search.
    d = width*8
    p = d+48
    room = net-(56+3*d)-min(65536,max(4096,(net-p*c)//8))
    if room < p*c:
        return 0
    return max(c, min(room//p, (room-p*c)//24, (room-(d+24)*c)//48))


def grid():
    states = replacements = denied = interior = 0
    for width in (1, 3, 12, 128, 1024, 4096):
        slot = 48+8*width
        for slots in (4, 8, 17, 32, 61, 128):
            # Duplicate endpoints when integer division coincides are
            # kept to check the exact traversal used by the worker.
            for allowance in (0, slots//2, slots-1, slots):
                for skew in (0, 47):
                    total = slots*slot+48*allowance+skew
                    nets = [max(0, total-24-8*width)]
                    nets.extend(slots//2*slot+f for f in (
                         4095,4224,32767,32768,32769,524287,524288,524289))
                    for net in nets:
                        need = 56+24*width+min(65536,max(4096,net//8))
                        if net+24 > total or net < need:
                            continue
                        outcomes = [score(width, net, c) for c in range(slots+1)]
                        for rows in range(1, slots+1):
                            states += 1
                            possible = range(rows, min(allowance+1, slots))
                            chosen = max(possible, key=outcomes.__getitem__, default=slots)
                            if outcomes[chosen] > outcomes[slots]:
                                replacements += 1
                                interior += chosen > rows
                            elif max(outcomes[rows:]) > outcomes[slots]:
                                denied += 1
    return states, replacements, denied, interior


def verify_grid(text):
    actual = read(text, "grid")[0]
    expected = grid()
    if actual != list(map(str, expected)):
        raise ValueError("capacity grid changed")
    return dict(zip(SOURCES["grid"][1], expected, strict=True))


def compare(cells, keys, mode):
    def successes(arm):
        return {k for k in keys if cells[k][arm]["status"] == "ok"}
    before, after = successes("fixed"), successes(mode)
    diff = [cells[k][mode]["peak"]-cells[k]["fixed"]["peak"] for k in before & after]
    charges = [cells[k][mode] for k in keys]
    return dict(
        fixed=len(before), completed=len(after), calls=len(keys), failed=sorted(keys-after),
        gained=sorted(after-before), lost=sorted(before-after),
        higher_peak=sum(d>0 for d in diff), lower_peak=sum(d<0 for d in diff),
        largest_increase=max([0, *diff]),
        committed_calls=sum(r["committed"]>0 for r in charges),
        committed_bytes=sum(r["committed"] for r in charges),
        denied_bytes=sum(r["denied"] for r in charges),
    )


def results():
    cells = verify_joins((ROOT / "contraction.tsv").read_text())
    previous = verify_prior((ROOT / "lengths.tsv").read_text())
    for k, controls in previous.items():
        if any(cells[k]["fixed"][c] != controls["bits"][c] for c in PRIOR if c != "mode"):
            raise ValueError("previous baseline changed")
    primary = {("wide", *job) for job in plan.PRIMARY}
    other = {k for k in previous if k[0] != "exact"} - primary
    cohorts = {"primary": primary, "boundaries": other}
    for profile in ("exact", "edge", "fan", "price"):
        cohorts[profile] = {k for k in cells if k[0] == profile}
    if sum(map(len,cohorts.values())) != len(cells) or set().union(*cohorts.values()) != set(cells):
        raise ValueError("cohort mismatch")
    failures = [modes[f] for modes in cells.values() for f in plan.FAULTS if f in modes]
    return dict(
        previous=len(previous), public=verify_public((ROOT / "contraction-public.tsv").read_text()),
        grid=verify_grid((ROOT / "contraction-grid.tsv").read_text()),
        faults=dict(calls=len(failures), injected=sum(r["failed"]>0 for r in failures),
                    recovered=sum(r["failed"]>0 and r["status"]=="ok" for r in failures),
                    denied=sum(r["denied"]>0 for r in failures),
                    skipped=sum(r["requested"]==0 for r in failures),
                    bytes_failed=sum(r["failed"] for r in failures)),
        cohorts={group: {m: compare(cells, keys, m) for m in ("shrink", "contract")}
                 for group, keys in cohorts.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path)
    parser.add_argument("--source", choices=SOURCES, default="joins")
    args = parser.parse_args()
    print(extract(args.extract.read_text(), args.source) if args.extract else json.dumps(results(), indent=2, sort_keys=True))
