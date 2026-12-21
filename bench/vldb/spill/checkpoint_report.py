"""Verify byte positions, retained output and fallback charges on every restart."""
import argparse
import json
from pathlib import Path

from . import checkpoint as plan, checkpoint_bound as bound
from .tentative_report import ROOT, verify_joins as previous

QUOTA = ("extra","invalidations","discarded","skipped_bytes","replay_records",
         "replay_consumed","peak","unwound","aborted")
INTERRUPT = ("after","kept","skipped_bytes","replay_records","replay_fetched","unwound","aborted")
SOURCES = {
    "joins": ("checkpoint-check ",(*plan.HEADER,"valid"),371),
    "public": ("checkpoint-sparql ",("codec","mode","ids","rows","valid"),18),
    "credit": ("checkpoint-credit ",("rows","first","second"),3),
    "clip": ("checkpoint-clip ",(*plan.HEADER[5:],"valid"),3),
    "codec": ("checkpoint-codec ",("codec","gate","rows","rewinds","kept","records","bytes",
                                 "trial","replay","peak","spill"),6),
    "quota": ("checkpoint-quota ",QUOTA,2),
    "interrupt": ("checkpoint-interrupt ",INTERRUPT,2),
}


def extract(text, source):
    marker, header, count = SOURCES[source]
    rows = [line.split(marker,1)[1].split() for line in text.splitlines() if marker in line]
    if len(rows)!=count or any(len(row)!=len(header) for row in rows):
        raise ValueError(f"missing or malformed {source} capture")
    return "\n".join("\t".join(row) for row in [header,*rows])


def verify(text, source):
    _,header,count = SOURCES[source]
    rows = [line.split("\t") for line in text.splitlines()]
    if len(rows)!=count+1 or tuple(rows[0])!=header:
        raise ValueError(f"wrong {source} shape")
    for i,(row,expected) in enumerate(zip(rows[1:],expect(source),strict=True),1):
        if row!=list(map(str,expected)):
            raise ValueError(f"unexpected {source} result at line {i+1}")
    return count


def expect(source):
    if source=="joins":
        return ((*row,1) for row in plan.forecast())
    if source=="public":
        return ((codec,mode,ids,192,"true") for codec in range(3)
                for mode in ("seek","hold","hold_priced") for ids in ("false","true"))
    if source=="credit":
        return ((m,*peaks) for m,peaks in zip((198,216,217),bound.sharp()["peaks"],strict=True))
    if source=="clip":
        return ((mode,*plan.predict("single",27,40,25,"back",mode),1) for mode in plan.MODES)
    if source=="codec":
        return codecs()
    if source=="quota":
        return quota()
    if source=="interrupt":
        return [("false",0,0,0,0,40+72*528,25552),
                ("true",258,439*8,440,440*32,40+72*529+21696+4224,25552)]
    raise ValueError("unknown capture")


def codecs():
    for codec in range(3):
        for gate in ("false","true"):
            # Under raw records or a disabled retention gate the
            # earlier build is flat. Its capacity is 384, versus 528
            # slots with the retained narrow first build.
            kept = 258 if codec and gate=="true" else 114
            skipped = 440-259+kept
            unit = 8 if codec else 32
            peak = 64048 if kept==258 else 64065
            spill = 25552 if codec else 1906*32
            yield (codec,gate,529,1,kept,skipped,skipped*unit,440+skipped+1,880-skipped,peak,spill)


def quota():
    # A competing reservation is taken between the rollback and the new
    # plan. Both inputs reopen at zero after losing the saved position.
    for extra in (1,500):
        total = plan.TOTAL-extra
        net = total-21696
        path = plan.prior.base.solve(528,range(270,net//72+1),
                lambda c:plan.reach(net,c),
                lambda x,y:plan.prior.base.peak(270,x,y,True)<=total)
        last = path[-1]
        maximum = plan.reach(net,last)
        if maximum!=last:
            raise ValueError("unregistered continuation")
        live = 40+72*last+21696+4224
        failed = maximum<529
        probes = min(440,(440-259)+maximum-270+1)
        yield (extra,1,258,0,440+probes,440*32+probes*8,live+extra,
               live*failed,25552*failed)


def jobs(text):
    verify(text,"joins")
    cases = {}
    for row in plan.forecast():
        e = dict(zip(plan.HEADER,row,strict=True))
        cell = cases.setdefault(row[:5],{})
        if e["mode"] in cell:
            raise ValueError("duplicate arm")
        if e["requested"]!=e["committed"]+e["denied"]+e["failed"]:
            raise ValueError("unknown replacement outcome")
        if e["admitted"]<e["peak"] or e["peak"]>plan.CAP:
            raise ValueError("impossible reservation")
        cell[e["mode"]] = e
    earlier = previous((ROOT/"tentative.tsv").read_text())
    for key,arms in earlier.items():
        reference = arms["tentative"]
        if any(reference[f]!=cases[key]["restart"][f] for f in reference if f!="mode"):
            raise ValueError("earlier tentative result changed")
    for cell in cases.values():
        baseline = cell["restart"]
        for mode in ("seek","hold"):
            r = cell[mode]
            if any(r[x]!=baseline[x] for x in (
                    "status","rows","committed","first_request","spill","aborted",
                    "retained","trials","rewinds","trial_records","trial_consumed")):
                raise ValueError("different answer, path or trial")
            if r["discarded"]+r["kept"]!=baseline["discarded"]:
                raise ValueError("a private row is missing or double-counted")
            if r["replay_records"]+r["skipped_records"]!=baseline["replay_records"]:
                raise ValueError("a probe record is missing or double-counted")
            if r["replay_consumed"]+r["skipped_bytes"]!=baseline["replay_consumed"]:
                raise ValueError("a probe byte is missing or double-counted")
            steps = (r["first_request"]>0)+(r["committed"]>r["first_request"])
            cap = 24*r["kept"]
            if not 0<=r["admitted"]-baseline["admitted"]<=steps*cap:
                raise ValueError("wrong cumulative overlap charge")
            if not 0<=r["peak"]-baseline["peak"]<=cap:
                raise ValueError("wrong peak overlap charge")
    return cases


def summarize(cases,keys,mode):
    records = [cases[k][mode] for k in keys]
    reference = [cases[k]["restart"] for k in keys]
    def delta(field):
        return [a[field]-b[field] for a,b in zip(records,reference,strict=True)]
    def total(field):
        return sum(r[field] for r in records)
    def repeated(kind):
        return sum(r["trial_"+kind] for r in records if r["rewinds"])+sum(delta("replay_"+kind))
    return dict(cases=len(keys),completed=sum(r["status"]=="ok" for r in records),
                rewinds=total("rewinds"), headers=total("committed"),kept=total("kept"),
                discarded=total("discarded"), skipped_records=total("skipped_records"),
                skipped_bytes=total("skipped_bytes"), skipped_partners=total("within_probe"),
                partial_probes=sum(r["within_probe"]>0 for r in records),
                replay_consumed=total("replay_consumed"),replay_fetched=total("replay_fetched"),
                extra_consumed=repeated("consumed"),extra_fetched=repeated("fetched"),
                extra_admitted=sum(delta("admitted")), higher_peak=sum(x>0 for x in delta("peak")),
                max_peak_delta=max(delta("peak"),default=0))


def results():
    cases = jobs((ROOT/"checkpoint.tsv").read_text())
    old = list(plan.prior.cases())
    groups = {"all": list(cases), "earlier":old,"added":[k for k in cases if k not in old]}
    return dict(
        cohorts={name:{m:summarize(cases,keys,m) for m in plan.MODES} for name,keys in groups.items()},
        failed=[k for k,c in cases.items() if c["restart"]["status"]!="ok"],
        injected=[[*key,name,r["status"],r["failed"]] for key,cell in cases.items()
                  for name,r in cell.items() if name.startswith("hold_fail")],
        checks={key:verify((ROOT/f"checkpoint-{key}.tsv").read_text(),key)
                for key in SOURCES if key!="joins"},
        graph=bound.uniqueness(), witness=bound.sharp(),
    )


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=SOURCES,default="joins")
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    print(extract(args.extract.read_text(),args.source) if args.extract else json.dumps(results(),indent=2,sort_keys=True))
