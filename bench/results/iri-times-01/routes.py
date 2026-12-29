"""Untimed CLI diagnostics. Rebuild the original 39-row control and marker ledger."""

import json
import re
from pathlib import Path

import contract as c
import protocol as p

MANIFEST = "a13f708139862beadcbf996c1d61579cf5e2f7cc37b1772343f3496a17b4636b"
RUNS = "495140f5f00b856d7a6e4237fd560a19d9ae0601c26368e4878fa722f8c7c8c5"
FIELDS = ("panel arm case producer producer_in producer_out iri input objects selected "
          "step batches jumps proved skipped_rows fence accepted declined considered "
          "skipped_blocks loaded fence_hits explain_sha").split()
SEED = r"physical iri-in route=(?P<iri>\S+)"
PATTERNS = (
    SEED + r" input=(?P<input>\d+) rows=(?P<selected>\d+)",
    SEED + r" objects=(?P<objects>\d+) rows=(?P<selected>\d+)",
    r"physical merge-step method=(?P<step>\w+) batches=(?P<batches>\d+) jumps=(?P<jumps>\d+) "
    r"proved=(?P<proved>\d+) skipped=(?P<skipped_rows>\d+)",
    r"physical merge-sip request=fence outcome=(?P<fence>\w+) accepted=(?P<accepted>\d+) "
    r"declined=(?P<declined>\d+) considered=(?P<considered>\d+) skipped=(?P<skipped_blocks>\d+) "
    r"loaded=(?P<loaded>\d+) fence_hits=(?P<fence_hits>\d+)",
)


def assignments():
    for panel in ("A", "B"):
        for arm,env in p.policies(panel,panel=="A").items():
            for case in p.PANELS[panel]:
                yield panel,arm,case,env


def markers(row):
    lines=[]
    if row["iri"]:
        size = "input={input}" if row["iri"]=="ids" else "objects={objects}"
        lines.append(("physical iri-in route={iri} "+size+" rows={selected}").format(**row))
    if row["step"]:
        lines.append(("physical merge-step method={step} batches={batches} jumps={jumps} "
                      "proved={proved} skipped={skipped_rows}").format(**row))
    if row["fence"]:
        lines.append(("physical merge-sip request=fence outcome={fence} accepted={accepted} "
                      "declined={declined} considered={considered} skipped={skipped_blocks} "
                      "loaded={loaded} fence_hits={fence_hits}").format(**row))
    return lines


def parse(lines):
    result={}
    for line in lines:
        matches = [m for pat in PATTERNS if (m := re.fullmatch(pat, line))]
        p.check(len(matches)==1 and set(result).isdisjoint(matches[0].groupdict()), "unexpected route")
        result.update(matches[0].groupdict())
    return result


def verify(data):
    header,*body=data.decode("ascii").splitlines()
    p.check(header.split("\t")==FIELDS,"route columns")
    records,normalized=[],[]
    for (panel,arm,case,env),line in zip(assignments(),body,strict=True):
        row={k:None if v=="-" else v for k,v in zip(FIELDS,line.split("\t"),strict=True)}
        activation=markers(row)
        n=sum(int(r["products"]["value"]) for r in p.oracle(case))
        access="cursor" if case=="types3" or (case=="types4" and arm=="postings") else "merge"
        expected=dict(panel=panel,arm=arm,case=case,producer=access,producer_in=n,producer_out=n,
                      explain_sha=c.digest(row["explain_sha"]), **parse(activation))
        normalized.append(expected)
        ref=p.reference(case)
        grade={k:ref[k] for k in ("bag","ordered","jena","rows")}
        record=dict(panel=panel,mode=arm,case=case,options=env,source=ref["sent"],grade=grade,
                    activation=activation,query=[0,p.sha(p.engine_body(case)+b"\n")],
                    explain=[0,expected["explain_sha"]])
        records.append((json.dumps(record,sort_keys=True)+"\n").encode())
    p.check(data==c.tsv(FIELDS,normalized) and p.sha(b"".join(records))==RUNS,
            "route projection or reconstructed ledger mismatch")


def collect(folder):
    """Extract method and non-clock counters only. Do not expose query text or host paths."""
    root=Path(folder).resolve(strict=True)
    raw=(root/"SHA256SUMS").read_bytes()
    p.check(p.sha(raw)==MANIFEST,"diagnostic inventory")
    objects={}
    for entry in raw.decode("ascii").splitlines():
        token,key=entry.split("  ")
        path=root/key
        p.check(key not in objects and path.resolve()==path and path.parent==root
                and path.is_file() and path.stat().st_size <= 1<<20,"diagnostic member")
        objects[key]=path.read_bytes()
        p.check(p.sha(objects[key])==token,"diagnostic digest")
    runs=objects["runs.jsonl"]
    p.check(p.sha(runs)==RUNS and objects["diagnostics.rc"]==b"0\n","diagnostic closure")
    rows=[]
    for (panel,arm,case,env),record in zip(assignments(),runs.splitlines(),strict=True):
        key="-".join([panel,arm,case])
        response=objects[key+".query"]
        trace=objects[key+".explain"]
        r=p.decode(record)
        p.check(r["query"]==[0,p.sha(response)] and response==p.engine_body(case)+b"\n"
                and r["explain"]==[0,p.sha(trace)] and r["options"]==env,"diagnostic outputs")
        lines=trace.decode().splitlines()
        physical=[line for line in lines if line.startswith("physical ")]
        p.check(physical==r["activation"],"marker sequence")
        methods=re.findall(rb"\[\?product producer \?maker\] access=(\w+) in=(\d+) out=(\d+)",trace)
        p.check(len(methods)==1,"producer method")
        producer,n,m=(v.decode("ascii") for v in methods[0])
        rows.append(dict(panel=panel,arm=arm,case=case,producer=producer,producer_in=n,producer_out=m,
                         explain_sha=p.sha(trace),**parse(physical)))
    result=c.tsv(FIELDS,rows)
    verify(result)
    return result
