"""Only in-memory synthetic records. No child, graph file or clock."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import runpy
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import (KIT, OUTPUTS, SEAL, SEG, SOURCES, digest, need, parse_manifest, physical,
                    schedule, verify)
from records import FORWARD, WIRE, ledger, plan, projected_inputs, row
from truth import HEAD, prove

MARK = "a"*64
BAD = 0


def reject(task, *args):
    global BAD
    try:
        task(*args)
    except (ValueError, KeyError, TypeError, IndexError, OSError):
        BAD += 1
        return
    raise RuntimeError("admitted altered fixture")


def model():
    return dict(totals=dict(predicates=521, triples=7023, answer=4358041),
                queries=dict(nnz=1539),
                files={k:[3744 if "sparse.bin" in k else 3741,MARK] for k in OUTPUTS})


def receipts(proof, parent=None):
    services = {tool:[12,digest(tool.encode())] for tool in SOURCES}
    p = plan(MARK,"tiny",services,None,None,["darwin","arm64"])
    stage = "time" if parent else "acquire"
    header = dict(plan=p,phase=stage,parent=parent["pin"] if parent else None,
                  registration="c"*64,registration_bytes=192)
    expected = projected_inputs(p)
    if parent:
        expected.update({"acquire/"+k:v for k,v in parent["files"].items()})
    data = dict(header=header, before=dict(ns=5,files=deepcopy(expected)),
                after=dict(ns=11,files=deepcopy(expected)), events=[])
    for i,job in enumerate(schedule(stage),1):
        rc = dict(job=job, exit=0, killed=False, start_ns=i*10000, end_ns=i*10000+500,
                  wall_ns=500, user_us=0, system_us=0, major=0, minor=15, rss_bytes=12345)
        body = b""
        if parent:
            direct = job["arm"] == "direct"
            body = row((FORWARD if direct else WIRE).split())
            for trial in range(3):
                fields = [trial,job["mode"],521,7023]
                if not direct:
                    fields.append(1539)
                size = SEG["tiny"][0] if direct else proof["files"]["wire/"+job["arm"]+".bin"][0]
                fields.extend([4358041,30+trial,size,0 if job["arm"] == "sparse" else 128])
                if direct:
                    fields.extend([100,64])
                body += row(fields)
        data["events"].append(dict(rc=rc,stdout=body.decode("ascii")))
    return data


def evaluate(proof):
    a = receipts(proof)
    first = ledger(MARK,a,proof)
    base = receipts(proof,first)
    result = ledger(MARK,base,proof,first)
    need(len(result["tables"]["calls.tsv"].splitlines()) == 37,"all schedule rows")
    need(len(result["tables"]["paired.tsv"].splitlines()) == 19,"paired comparisons")
    jobs = base["events"]
    need(len(jobs) == 12,"assignment")
    order = [j["rc"]["job"]["args"] for j in jobs]
    need(order[:6] == order[6:][::-1],"mirrored order")
    for field,value in [("killed",True),("exit",-6),("minor",True),("end_ns",0),
                        ("wall_ns",42),("rss_bytes",9<<30),("start_ns",510)]:
        x=deepcopy(base)
        x["events"][2]["rc"][field] = value
        reject(ledger,MARK,x,proof,first)
    for i,a,b in [(0,"4358041","4358042"),(1,"1539","1538"),(2,"3744","3745"),
                  (3,"30","3333"),(4,"q11","batch"),(5,"\n","\r\n"),
                  (6,"1\tbatch","0\tbatch"),(0,"\t100\t64","\t100\t999")]:
        x=deepcopy(base)
        body=x["events"][i]["stdout"]
        need(a in body,"mutation source")
        x["events"][i]["stdout"]=body.replace(a,b,1)
        reject(ledger,MARK,x,proof,first)
    for action in range(8):
        x=deepcopy(base)
        if action == 0:
            x["events"].pop()
        elif action == 1:
            x["events"][1],x["events"][3]=x["events"][3],x["events"][1]
        elif action == 2:
            x["header"]["parent"]="f"*64
        elif action == 3:
            x["header"]["plan"]["time"][3]["args"][3]="3"
        elif action == 4:
            x["header"]["registration"]="b"*64
        elif action == 5:
            del x["before"]["files"]["acquire/"+SEAL]
        elif action == 6:
            x["after"]["files"]["seg"][1]="b"*64
        else:
            x["events"][5]["stdout"] += "extra\n"
        reject(ledger,MARK,x,proof,first)
    reject(parse_manifest,b"a"*64+b"  ../escape\n")
    reject(parse_manifest,(b"a"*64+b"  repeated\n")*2)


def synthetic(root):
    verify(root,SOURCES["reverse"],KIT)
    oracle=runpy.run_path(str(root/"fixture.py"))
    matrices=[oracle["truth"](i,sorted(set(edges)))[0]
              for i,(_,edges) in enumerate(oracle["cases"]())]
    raw=HEAD.pack(b"TLJDM001",521)+b"".join(matrices)
    evidence=prove(BytesIO(raw),"tiny",None)
    need(evidence["files"]["wire/sparse.bin"] == [3744,
         "5c86101dbb02d73dd9de909af4e30a587cdd2192212f747d65a5ebd3bedff664"],"sparse oracle")
    need(evidence["files"]["wire/adaptive.bin"] == [3741,
         "ab2e567fe49345a07a99801b776b138f40f3c59ac4ef10975f8e447f012be7de"],"adaptive oracle")
    for body in (raw+b"x",raw[:28],raw[:12]+b"\xff"+raw[13:],raw[:28]+b"\x00"*4+raw[32:]):
        reject(prove, BytesIO(body), "tiny", None)
    return evidence


if __name__ == "__main__":
    need(len(sys.argv) in (1,2),"tests.py [oracle-source]")
    data=synthetic(physical(sys.argv[1])) if len(sys.argv)>1 else model()
    evaluate(data)
    print("synthetic",len(sys.argv)>1,"12 sessions, 36 sweeps, 18 paired cells, rejections",BAD)
