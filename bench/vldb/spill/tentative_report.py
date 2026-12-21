"""Reconstruct spill trials, compare the no-trial arm and account for restarts."""
import argparse
import json
from pathlib import Path

from . import tentative as plan, tentative_bound as bound
from .repacking_report import ROOT, verify_joins as controls

INTERRUPT = ("phase", "unwound", "spill", "aborted", "trials", "rewinds", "discarded",
             "trial_records", "trial_consumed", "replay_records", "replay_consumed",
             "requested", "committed", "peak")
SOURCES = {
    "joins": ("trial-check ",(*plan.HEADER,"valid"),424),
    "interrupt": ("trial-interrupt ",INTERRUPT,5),
    "public": ("trial-sparql ",("codec","mode","ids","rows","valid"),18),
    "last": ("trial-last ",bound.HEADER,8),
}


def extract(text, source):
    marker, header, count = SOURCES[source]
    rows = [line.split(marker,1)[1].split() for line in text.splitlines() if marker in line]
    if len(rows) != count or any(len(row) != len(header) for row in rows):
        raise ValueError(f"missing or malformed {source} capture")
    return "\n".join("\t".join(row) for row in [header,*rows])


def check(text, source, expected):
    rows = [line.split("\t") for line in text.splitlines()]
    _, header, count = SOURCES[source]
    if len(rows) != count+1 or tuple(rows[0]) != header:
        raise ValueError(f"wrong {source} shape")
    for i,(row,goal) in enumerate(zip(rows[1:],expected,strict=True),1):
        if row != list(map(str,goal)):
            raise ValueError(f"unexpected {source} result at line {i+1}")
    return count


def verify_public(text):
    return check(text,"public",((codec,mode,ids,192,"true") for codec in range(3)
                    for mode in plan.MODES[1:] for ids in ("false","true")))


def verify_interrupt(text):
    # At the rewind barrier only metadata and the original capacity
    # remain. A successful second move installs 699 paid slots.
    table, scan = plan.ring(185)+24*185, 4096+128
    first, installed = 40+514*72, 40+699*72
    peak = plan.prefix("via",185,399)[2]
    old, final = first+table+scan, installed+table+scan
    request, both = 399*48,(399+699)*48
    partial = 40+plan.base.peak(399,514,399,True)
    prefix = (15352,15352,1)
    first_pass = (1,115,370,7400)
    return check(text,"interrupt",[
        ("first",old,*prefix,0,0,185,5920,0,0,0,0,peak),
        ("rewound",first,*prefix,*first_pass,0,0,0,0,peak),
        ("replacement",partial,*prefix,*first_pass,0,0,request,0,peak),
        ("second",final,*prefix,*first_pass,185,5920,both,both,final),
        ("after",installed,*prefix,*first_pass,370,7400,both,both,final),
    ])


def verify_last(text):
    check(text,"last",bound.predicted())
    return bound.verify()


def verify_joins(text):
    check(text,"joins",((*row,1) for row in plan.forecast()))
    previous = controls((ROOT/"repacking.tsv").read_text())
    cases = {}
    for row in plan.forecast():
        result = dict(zip(plan.HEADER,row,strict=True))
        mode = result["mode"]
        cell = cases.setdefault(row[:5],{})
        if mode in cell:
            raise ValueError("duplicate mode")
        if result["peak"] > plan.CAP or result["admitted"] < result["peak"]:
            raise ValueError("impossible peak")
        for phase in ("trial","replay"):
            used, fetched = (result[phase+"_"+name] for name in ("consumed","fetched"))
            if not 0 <= used <= fetched <= sum(plan.files(*row[:2])):
                raise ValueError("invalid reader counts")
        if result["requested"] != result["committed"]+result["denied"]+result["failed"]:
            raise ValueError("replacement outcome unaccounted")
        cell[mode] = result
    for key, arms in previous.items():
        before = arms["double_credit"]
        now = cases[(*key,"front")]["dispatch"]
        if any(before[key]!=now[key] for key in before if key!="mode"):
            raise ValueError("dispatch arm diverged from previous run")
    for key,cell in cases.items():
        status = cell["dispatch"]["status"]
        for mode in plan.MODES:
            if cell[mode]["status"] != status:
                raise ValueError("different completion set")
        for weight in (1,4):
            row = cell[f"price{weight}"]
            base = cell["dispatch"]["committed"]
            cost = row["committed"]+weight*extra(row,"consumed")
            oracle = min(base,cell["tentative"]["committed"])
            if cost-oracle > min(base,weight*sum(plan.files(*key[:2]))):
                raise ValueError("regret exceeds deterministic bound")
    return cases


def extra(row, field):
    return row["trial_"+field] if row["rewinds"] else 0


def summarize(cases, keys, mode):
    records = [cases[k][mode] for k in keys]
    prior = [cases[k]["dispatch"] for k in keys]
    def delta(field):
        return [x[field]-y[field] for x,y in zip(records,prior,strict=True)]
    def total(field):
        return sum(r[field] for r in records)
    peaks, admitted = delta("peak"), delta("admitted")
    return dict(
        completed=sum(r["status"]=="ok" for r in records),
        trials=total("trials"), rewinds=total("rewinds"), discarded=total("discarded"),
        headers=total("committed"), saved=-sum(delta("committed")),
        repeated_records=sum(extra(r,"records") for r in records),
        repeated_consumed=sum(extra(r,"consumed") for r in records),
        repeated_fetched=sum(extra(r,"fetched") for r in records),
        extra_retained=sum(delta("retained")),
        higher_peak=sum(x>0 for x in peaks), lower_peak=sum(x<0 for x in peaks),
        max_peak_increase=max([0,*peaks]), max_peak_decrease=-min([0,*peaks]),
        more_admitted=sum(x>0 for x in admitted), fewer_admitted=sum(x<0 for x in admitted),
        net_admitted=sum(admitted),
    )


def results():
    cells = verify_joins((ROOT/"tentative.tsv").read_text())
    groups = {
        "primary": [("wide",*k,"front") for k in plan.base.prior.PRIMARY],
        "boundaries": [("wide",*k,"front") for k in plan.base.prior.BOUNDARIES]
                       + [("shifted",*k,"front") for k in plan.base.prior.MATCHED],
        "other": list(cells)[40:84],
        "additional": list(cells)[84:],
    }
    if sorted(k for g in groups.values() for k in g)!=sorted(cells):
        raise ValueError("overlap or hole")
    def panel(keys):
        return {m:summarize(cells,keys,m) for m in plan.MODES}
    return dict(
        public=verify_public((ROOT/"tentative-public.tsv").read_text()),
        interruptions=verify_interrupt((ROOT/"tentative-interrupt.tsv").read_text()),
        witness=verify_last((ROOT/"tentative-last.tsv").read_text()),
        cohorts={name:panel(g) for name,g in groups.items()}, all=panel(list(cells)),
        failures=[k for k,cell in cells.items() if cell["dispatch"]["status"]!="ok"],
        injected={mode:dict(outcomes=[[*k,r[mode]["status"],r[mode]["failed"]]
                   for k,r in cells.items() if mode in r]) for mode in plan.FAULTS},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=SOURCES,default="joins")
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    print(extract(args.extract.read_text(),args.source) if args.extract else json.dumps(results(), indent=2,sort_keys=True))
