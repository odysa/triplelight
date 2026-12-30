"""Certificate driver for authenticated SEG margin extraction."""
from pathlib import Path
import os
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import checks
import sealed as io
from sealed import need, physical, load, save, encode

FILES = {"registration.json","hist.tsv","moments.tsv","control.tsv","admission.json",
         "rehash.json","worker.rc"}


def registration(kit,kind,binary):
    need(kind in io.GRAPHS and re.fullmatch("[0-9a-f]{64}",binary),"campaign or worker")
    return dict(protocol="margin-01",kind=kind,kit=kit,binary=binary,
                seg=list(io.GRAPHS[kind]),timeout=25 if kind=="tiny" else 900,
                control=None if kind=="tiny" else [checks.ANS,checks.AUDIT])


def reference(kind,paths):
    need(len(paths)==(0 if kind=="tiny" else 2),"reference paths")
    return checks.fixture() if kind=="tiny" else (checks.references(*map(Path,paths)),None)


def derive(folder,reg,refs,expected):
    raw = checks.encode_control(refs)
    need((folder/"control.tsv").read_bytes()==raw,"control drift")
    totals = checks.reconcile(folder,refs,expected)
    start = load(folder/"admission.json")
    end = load(folder/"rehash.json")
    need(start["files"]==end["files"] and min(start["ns"],end["ns"])>0,"file changes")
    seg,worker = start["files"]["seg"],start["files"]["worker"]
    need(seg[:2]==reg["seg"] and worker[1]==reg["binary"] and
         0<worker[0]<=32<<20 and seg[2]%512==worker[2]%512==0,"input receipts")
    process = load(folder/"worker.rc")
    io.validate(process,reg["timeout"])
    return dict(stage="histogram",complete=True,totals=totals,kind=reg["kind"],kit=reg["kit"],
                admission_ns=start["ns"],rehash_ns=end["ns"],process=process,
                hist=io.digest(folder/"hist.tsv"),control=io.digest(folder/"control.tsv"),
                hist_bytes=(folder/"hist.tsv").stat().st_size)


def audit(kit,directory,seal,*paths):
    folder = physical(Path(directory))
    io.verify(folder,seal)
    need({p.name for p in folder.iterdir()}==FILES|{"report.json",io.SEAL},"inventory")
    reg = load(folder/"registration.json")
    kind = reg["kind"]
    need(encode(reg)==encode(registration(kit,kind,reg["binary"])),"registration")
    report = derive(folder,reg,*reference(kind,paths))
    need(encode(load(folder/"report.json"))==encode(report),"histogram replay")
    return dict(evidence=seal,hist=report["hist"],control=report["control"],**report["totals"])


def run(kit,kind,worker,binary,seg,directory,*paths):
    reg = registration(kit,kind,binary)
    folder = physical(Path(directory))
    need(not folder.is_relative_to(io.HOME),"external output only")
    folder.mkdir(mode=0o700)
    try:
        save(folder/"registration.json",reg)
        refs,expected = reference(kind,paths)
        io.write(folder/"control.tsv",checks.encode_control(refs))
        files = dict(worker=(Path(worker),None,binary),seg=(Path(seg),*reg["seg"]))
        with io.immutable(files) as (steady,hashes):
            save(folder/"admission.json",hashes())
            io.observe(folder,"worker",[worker,seg],"hist.tsv","moments.tsv",reg["timeout"],steady)
            save(folder/"rehash.json",hashes())
        io.verify(io.HOME,kit,io.KIT)
        need({p.name for p in folder.iterdir()}==FILES,"worker inventory")
        save(folder/"report.json",derive(folder,reg,refs,expected))
    except BaseException as exc:
        save(folder/"failure.json",dict(error=type(exc).__name__,reason=str(exc)[:2048]))
        sys.stderr.buffer.write(encode(dict(incomplete=io.close(folder,"INCOMPLETE.sha256"))))
        raise
    return audit(kit,directory,io.close(folder),*paths)


if __name__=="__main__":
    os.umask(0o077)
    mode,kit,*args = sys.argv[1:]
    io.verify(io.HOME,kit,io.KIT)
    need(mode in ("run","audit"),"run or audit")
    sys.stdout.buffer.write(encode((run if mode=="run" else audit)(kit,*args)))
