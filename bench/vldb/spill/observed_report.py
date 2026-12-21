"""Verify observation cost, exact saved bytes and every hidden gap."""
import argparse
import json
from pathlib import Path

from . import observed as plan, observed_bound as bound
from .checkpoint_report import ROOT

SOURCES = {
    "joins": ("observed-check ",(*plan.HEADER,"valid"),237),
    "public": ("observed-sparql ",("codec","mode","ids","rows","valid"),18),
    "interrupt": ("observed-interrupt ",("after","kept","skipped","replay","unwound","aborted"),2),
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
    if source=="interrupt":
        table = 256*(8+16)+3616
        return [("false",0,0,0,40+72*514,16676),
                ("true",42,4532,256,40+72*300+table+4224,16676)]
    return ((codec,mode,raw,192,"true") for codec in range(3)
            for mode in ("value0","value1","value128") for raw in ("false","true"))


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
            raise ValueError("duplicate observation")
        cell[row[5]] = dict(zip(plan.HEADER[6:],row[6:],strict=True))
    for key,cell in cases.items():
        control = cell["hold"]
        if not key[-1].startswith("gap"):
            for mode in ("hold","pay65535"):
                if tuple(cell[mode].values())[:-4]!=plan.base.predict(*key,mode):
                    raise ValueError("earlier paid prefix changed")
        for mode,data in cell.items():
            for k in ("status","rows","rewinds","trial_consumed","trial_fetched","spill","aborted"):
                if data[k]!=control[k]:
                    raise ValueError(f"unexpected change to {k}")
            if data["kept"]+data["discarded"]!=control["kept"]+control["discarded"]:
                raise ValueError("unaccounted trial row")
            if data["replay_consumed"]+data["skipped_bytes"]!=control["replay_consumed"]+control["skipped_bytes"]:
                raise ValueError("unaccounted input byte")
            if not data["positions"]>=data["evaluations"]>=data["selections"]>=data["certificates"]:
                raise ValueError("inconsistent observation counts")
            if mode.startswith("all"):
                other = cell[mode.replace("all","value")]
                if any(data[k]!=other[k] for k in data if k not in plan.OBS):
                    raise ValueError("pruning changed the chosen checkpoint")
                if data["evaluations"]<other["evaluations"]:
                    raise ValueError("pruned observer inspected more prices")
        if key[0]=="wide" and key[-1].startswith("gap"):
            gap = int(key[-1][3:])
            wanted = gap if gap<=14 else 0
            pick = cell["bounded1"]
            if pick["kept"]!=wanted or pick["skipped_bytes"]!=(1000+8*gap if wanted else 0):
                raise ValueError("hidden-gap optimum missed")
    return cases


def summary(cases,mode):
    arm = [cell[mode] for cell in cases.values()]
    deltas = [cell[mode]["peak"]-cell["hold"]["peak"] for cell in cases.values()]
    sums = {k:sum(d[k] for d in arm) for k in (
        "kept","discarded","rewinds","committed","admitted","skipped_bytes",
        "replay_consumed","replay_fetched","within_probe",*plan.OBS)}
    return dict(jobs=len(arm),completed=sum(d["status"]=="ok" for d in arm),
                peak_up=sum(v>0 for v in deltas),peak_down=sum(v<0 for v in deltas),
                min_peak_delta=min(deltas),max_peak_delta=max(deltas),
                evaluations_without_restart=sum(d["evaluations"] for d in arm if not d["rewinds"]),
                **sums)


def results():
    cases = jobs((ROOT/"observed.tsv").read_text())
    ordinary = {k:c for k,c in cases.items() if "value1" in c}
    gap = {k:c for k,c in cases.items() if "bounded1" in c}
    return dict(
        panel={mode:summary(ordinary,mode) for mode in plan.MODES},
        earlier={mode:summary({k:c for k,c in ordinary.items() if not k[-1].startswith("gap")},mode)
                 for mode in plan.MODES},
        hidden={mode:summary(gap,mode) for mode in plan.GAP},
        failed=[[*k,mode] for k,c in cases.items() for mode,r in c.items() if r["status"]!="ok"],
        public=verify((ROOT/"observed-public.tsv").read_text(),"public"),
        interrupt=verify((ROOT/"observed-interrupt.tsv").read_text(),"interrupt"),
        finite=bound.tiny(),game=bound.fixture(),
    )


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",choices=SOURCES,default="joins")
    parser.add_argument("--extract",type=Path)
    args = parser.parse_args()
    print(extract(args.extract.read_text(),args.source) if args.extract else json.dumps(results(),indent=2,sort_keys=True))
