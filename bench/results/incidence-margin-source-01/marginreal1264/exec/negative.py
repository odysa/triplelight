"""Only for the small neutral control image produced by factory.py."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

GRAPH = "49b8ace095813ae91bb71fde9a53fd864f51cbdf77d34ca16258aa671cafbf5d"


def refusals(worker,inputs,out):
    body=inputs/"graph.seg"
    if body.stat().st_size>4<<20 or sha256(body.read_bytes()).hexdigest()!=GRAPH:
        raise ValueError("synthetic only")
    out.mkdir(mode=0o700)
    raw=(inputs/"policy.tsv").read_bytes()
    rows=raw.splitlines(keepends=True)
    malformed=[
        ("no_header",b"".join(rows[1:])),
        ("missing",b"".join(rows[:-1])),
        ("duplicate",b"".join(rows+[rows[-1]])),
        ("bad_integer",raw.replace(b"\n0\t",b"\n00\t",1)),
        ("bad_kind",raw.replace(b"forced",b"unknown",1))]
    for target in ("low","high","forced"):
        for col in (1,4,5):
            copy=rows.copy()
            index=next(i for i,r in enumerate(copy) if b"\t"+target.encode()+b"\t" in r)
            fields=copy[index].rstrip().split(b"\t")
            fields[col]=b"300000000"
            copy[index]=b"\t".join(fields)+b"\n"
            malformed.append((target+str(col),b"".join(copy)))
    errors=dict(no_header="policy heading",missing="missing policy",duplicate="policy boundaries",
                bad_integer="threshold range",bad_kind="policy kind")
    for target in ("low","high","forced"):
        errors[target+"1"]="policy boundaries"
        for col in ("4","5"):
            errors[target+col]="forced thresholds" if target=="forced" else f"bad {target} cut"
    for label,data in malformed:
        p=subprocess.run([worker,body,"trace","mixed"],input=data,capture_output=True,timeout=15)
        (out/(label+".err")).write_bytes(p.stderr)
        (out/(label+".partial")).write_bytes(p.stdout)
        expected=('Error: Custom { kind: InvalidData, error: "'+errors[label]+'" }').encode()+bytes([10])
        if p.returncode!=1 or p.stderr!=expected:
            raise RuntimeError("uncontrolled outcome "+label)
    print(len(malformed),"malformed controls rejected")


if __name__=="__main__":
    refusals(*(Path(x).resolve() for x in sys.argv[1:]))
