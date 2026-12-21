"""Cross-check the allowance experiment against the discrete path oracle."""
import argparse
import json
from pathlib import Path

from . import reprice as plan, reprice_bound as bound
from .checkpoint_report import ROOT

SOURCES = {
    "joins": ("reprice-check ",(*plan.HEADER,"valid"),150),
    "public": ("reprice-sparql ",("codec","mode","ids","rows","valid"),18),
}


def extract(text,source):
    marker,header,n = SOURCES[source]
    rows = [line.split(marker,1)[1].split() for line in text.splitlines() if marker in line]
    if len(rows)!=n or any(len(row)!=len(header) for row in rows):
        raise ValueError(f"missing or malformed {source} capture")
    return "\n".join("\t".join(row) for row in [header,*rows])


def expected(source):
    if source=="joins":
        return ((*row,1) for row in plan.forecast())
    return ((codec,mode,raw,192,"true") for codec in range(3)
            for mode in ("pay0","pay65535","gate65535") for raw in ("false","true"))


def verify(text,source):
    _,header,n = SOURCES[source]
    rows = [line.split("\t") for line in text.splitlines()]
    if len(rows)!=n+1 or tuple(rows[0])!=header:
        raise ValueError(f"wrong {source} shape")
    for i,(line,answer) in enumerate(zip(rows[1:],expected(source),strict=True),2):
        if line!=list(map(str,answer)):
            raise ValueError(f"unexpected {source} result on line {i}")
    return n


def jobs(text):
    verify(text,"joins")
    cases = {}
    for row in plan.forecast():
        cell = cases.setdefault(row[:5],{})
        if row[5] in cell:
            raise ValueError("duplicate allowance")
        cell[row[5]] = dict(zip(plan.HEADER[6:],row[6:],strict=True))
    for key,cell in cases.items():
        control = cell["hold"]
        if cell["pay0"]!=control:
            raise ValueError("fixed-price mismatch")
        if key[0]!="step" and tuple(control.values())!=plan.ref.predict(*key,"hold"):
            raise ValueError("old fixed-price prediction changed")
        prev = control
        for mode,data in cell.items():
            if not mode.startswith("pay"):
                continue
            choice,_,fault = mode.partition("_fail")
            old = cell[f"hold_fail{fault}"] if fault else control
            if old["status"]=="ok" and data["status"]!="ok":
                raise ValueError("completion lost after a replacement")
            if data["requested"]-old["requested"]>int(choice[3:]):
                raise ValueError("allowance exceeded")
            if fault:
                continue
            for k in ("status","rows","rewinds","trial_consumed","trial_fetched","spill","aborted"):
                if data[k]!=control[k]:
                    raise ValueError(f"unexpected change to {k}")
            if any(data[k]<prev[k] for k in ("kept","skipped_bytes","committed")):
                raise ValueError("nonmonotone prefix or charge")
            if data["kept"]+data["discarded"]!=control["kept"]+control["discarded"]:
                raise ValueError("unaccounted trial row")
            if data["replay_consumed"]+data["skipped_bytes"]!=control["replay_consumed"]+control["skipped_bytes"]:
                raise ValueError("unaccounted input byte")
            prev = data
    return cases


def summary(cases,mode):
    arm = [cell[mode] for cell in cases.values()]
    deltas = [cell[mode]["peak"]-cell["hold"]["peak"] for cell in cases.values()]
    sums = {k:sum(d[k] for d in arm) for k in (
        "kept","discarded","rewinds","committed","admitted","skipped_bytes",
        "replay_consumed","replay_fetched","within_probe")}
    return dict(jobs=len(arm),completed=sum(d["status"]=="ok" for d in arm),
                peak_up=sum(v>0 for v in deltas),peak_down=sum(v<0 for v in deltas),
                min_peak_delta=min(deltas),max_peak_delta=max(deltas),**sums)


def results():
    cases = jobs((ROOT/"reprice.tsv").read_text())
    full = ("hold","pay0","pay48","pay65535")
    return dict(
        all_cases={mode:summary(cases,mode) for mode in full},
        by_profile={p:{mode:summary({k:v for k,v in cases.items() if k[0]==p},mode)
                       for mode in ("hold","pay65535")} for p in sorted({k[0] for k in cases})},
        failed=[[*k,mode] for k,c in cases.items() for mode,r in c.items() if r["status"]!="ok"],
        injected=[[*k,mode,r["status"],r["failed"]] for k,c in cases.items()
                  for mode,r in c.items() if "_fail" in mode],
        public=verify((ROOT/"reprice-public.tsv").read_text(),"public"),
        finite=bound.verify(),
    )


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",choices=SOURCES,default="joins")
    parser.add_argument("--extract",type=Path)
    args = parser.parse_args()
    print(extract(args.extract.read_text(),args.source) if args.extract else json.dumps(results(),indent=2,sort_keys=True))
