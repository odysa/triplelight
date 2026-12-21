"""Check each charged transition and both owned and raw public query results."""
import argparse
import json
from pathlib import Path

from . import contraction as old, repacking as plan, repacking_curve as curve
from .contraction_report import ROOT, verify_joins as prior_controls
from .repacking_graph import verify as graph

SOURCES = {
    "joins": ("repack-check ", (*plan.HEADER,"valid"), 405),
    "public": ("repack-sparql ", ("codec","mode","ids","rows","valid"), 24),
    "grid": ("repack-grid ", ("checked",), 1),
    "curve": ("repack-curve ", curve.HEADER, 4),
}
ARMS = ("prior", *plan.BASIC)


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
    previous = prior_controls((ROOT / "contraction.tsv").read_text())
    cells = {k: {"prior": r["contract"]} for k, r in previous.items()}
    for observed, row in zip(read(text, "joins"), plan.forecast(), strict=True):
        if observed != [*map(str,row), "1"]:
            raise ValueError(f"unexpected result {row[:5]}")
        r = dict(zip(plan.HEADER, row, strict=True))
        key = row[:4]
        cell = cells.setdefault(key, {})
        if r["mode"] in cell:
            raise ValueError("duplicate arm")
        if r["requested"] != r["committed"]+r["denied"]+r["failed"]:
            raise ValueError("unclassified request")
        if r["first_request"] > r["requested"] or r["requested"]%48 or r["first_request"]%48:
            raise ValueError("invalid header arrays")
        if r["status"] == "ok" and (r["rows"] != r["early"]+r["late"] or r["aborted"]):
            raise ValueError("partial result or aborted file")
        if r["peak"] > plan.CAP or r["admitted"] < r["peak"]:
            raise ValueError("inconsistent charges")
        cell[r["mode"]] = r
    for cell in cells.values():
        for earlier, later in (("prior","single"), ("single","double"),
                               ("single","single_credit"), ("double","double_credit"),
                               ("single_credit","double_credit")):
            if cell[earlier]["status"] == "ok" and cell[later]["status"] != "ok":
                raise ValueError(f"lost {earlier} completion under {later}")
    return cells


def verify_public(text):
    expected = [[str(codec), mode, ids, "192", "true"] for codec in range(3)
                for mode in plan.BASIC for ids in ("false","true")]
    if read(text, "public") != expected:
        raise ValueError("missing or invalid typed answer")
    return len(expected)


def verify_grid(text):
    # Compute independently which test budgets can open an empty pair.
    checks = 4*4
    for w in (1, 3, 7, 128, 512, 4096):
        for a in (2, 9, 23, 61):
            for m in (1, (a+1)//2, a-1, a):
                for free in (48*m-1, 48*a, 48*a+4096, (96+16*w)*a):
                    for n in (1, a//2+1):
                        net = (48+8*w)*a+free-plan.ring(n)-8*w*n
                        if net >= 56+24*w+min(65536,max(4096,net//8)):
                            checks += 2*4
    if read(text, "grid") != [[str(checks)]]:
        raise ValueError("wrong graph search count")
    return checks


def verify_curve(text):
    if read(text, "curve") != [list(map(str,r)) for r in curve.minimum()]:
        raise ValueError("header price frontier changed")
    return curve.mix()


def profile(keys, cells):
    def successes(arm):
        return {k for k in keys if cells[k][arm]["status"] == "ok"}
    prior, after = successes("prior"), successes("double_credit")
    common = prior & after
    delta = [cells[k]["double_credit"]["peak"]-cells[k]["prior"]["peak"] for k in common]
    records = [cells[k]["double_credit"] for k in keys]
    return dict(cases=len(keys), completed=[len(successes(a)) for a in ARMS],
                gained=sorted(after-prior), lost=sorted(prior-after), failed=sorted(keys-after),
                higher_peak=sum(d>0 for d in delta), lower_peak=sum(d<0 for d in delta),
                max_peak_increase=max([0,*delta]), max_peak_decrease=-min([0,*delta]),
                transactions=sum((r["first_request"]>0)+(r["requested"]>r["first_request"]) for r in records),
                two_moves=sum(r["requested"]>r["first_request"] for r in records),
                requested_headers=sum(r["requested"] for r in records),
                committed_headers=sum(r["committed"] for r in records))


def path(record):
    return [n//48 for n in (record["first_request"], record["requested"]-record["first_request"]) if n]


def results():
    cells = verify_joins((ROOT / "repacking.tsv").read_text())
    groups = {"primary": {("wide",*k) for k in old.PRIMARY},
              "boundaries": {("wide",*k) for k in old.BOUNDARIES} |
                            {("shifted",*k) for k in old.MATCHED}}
    for name in ("exact","edge","fan","price","via","jump","risk","small","tiny"):
        groups[name] = {k for k in cells if k[0] == name}
    if set().union(*groups.values()) != set(cells) or sum(map(len,groups.values())) != len(cells):
        raise ValueError("incomplete groups")
    def completed(name, mode):
        return sum(cells[k][mode]["status"] == "ok" for k in groups[name])
    def witness(name):
        key = min(groups[name])
        return {mode:path(r) for mode,r in cells[key].items()}
    return dict(
        public=verify_public((ROOT/"repacking-public.tsv").read_text()),
        curve=verify_curve((ROOT/"repacking-curve.tsv").read_text()),
        grid=verify_grid((ROOT/"repacking-grid.tsv").read_text()), graph=graph(),
        arms=ARMS, cohorts={name:profile(keys,cells) for name,keys in groups.items()},
        witnesses={name:witness(name) for name in ("via","jump","risk","small")},
        controls={mode:completed(name,mode) for name,modes in (
            ("via",plan.FAULTS),("risk",("unguarded","unguarded_fail")),("small",("uncapped",)))
            for mode in modes},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path)
    parser.add_argument("--source", choices=SOURCES, default="joins")
    args = parser.parse_args()
    print(extract(args.extract.read_text(),args.source) if args.extract else json.dumps(results(), indent=2, sort_keys=True))
