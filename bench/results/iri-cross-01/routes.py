"""Untimed CLI diagnostics. Rebuild the original 81-row control and marker ledger."""

import json
import re
from pathlib import Path

import contract as c
import protocol as p

MANIFEST = "0bf414281a072265902ea2588ea0dfef3091d181db3ab2b26c1c4db6cf8d97ba"
RUNS = "2b53603e92a9f28d66ab5a4691a5b225bb70db70758e9848617716efbe5ca02f"
FIELDS = ("panel arm case producer producer_in producer_out iri input objects selected "
          "step batches jumps proved skipped_rows fence accepted declined considered "
          "skipped_blocks loaded fence_hits subject selected_blocks pulls frames projected "
          "decoded decoded_rows gathered emitted read_calls read_bytes allowance explain_sha").split()
SUBJECT = ("physical subject-access method={subject} accepted={accepted} declined={declined} "
           "considered={considered} selected={selected_blocks} fence_hits={fence_hits} pulls={pulls} "
           "frames={frames} projected={projected} decoded={decoded} decoded_rows={decoded_rows} "
           "gathered={gathered} emitted={emitted} read_calls={read_calls} read_bytes={read_bytes} "
           "bytes={allowance}")
SEED = r"physical iri-in route=(?P<iri>\S+)"
PATTERNS = (
    re.sub(r"{(\w+)}", lambda m: "(?P<"+m[1]+">[A-Za-z0-9]+)", SUBJECT),
    SEED + r" input=(?P<input>\d+) rows=(?P<selected>\d+)",
    SEED + r" objects=(?P<objects>\d+) rows=(?P<selected>\d+)",
    r"physical merge-step method=(?P<step>\w+) batches=(?P<batches>\d+) jumps=(?P<jumps>\d+) "
    r"proved=(?P<proved>\d+) skipped=(?P<skipped_rows>\d+)",
    r"physical merge-sip request=fence outcome=(?P<fence>\w+) accepted=(?P<accepted>\d+) "
    r"declined=(?P<declined>\d+) considered=(?P<considered>\d+) skipped=(?P<skipped_blocks>\d+) "
    r"loaded=(?P<loaded>\d+) fence_hits=(?P<fence_hits>\d+)",
)


def assignments():
    for panel in p.PANELS:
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
    if row["subject"]:
        lines.append(SUBJECT.format(**row))
    return lines


def parse(lines):
    result={}
    for line in lines:
        matches = [m for pat in PATTERNS if (m := re.fullmatch(pat, line))]
        p.check(len(matches)==1 and set(result).isdisjoint(matches[0].groupdict()), "unexpected route")
        result.update(matches[0].groupdict())
    return result


def constraints(row, env, n):
    """Check the arm, observed consumer, admission and frame accounting separately."""
    merge = row["producer"] == "merge"
    choice = env.get("TL_SUBJECT_ACCESS") if merge else None
    expect = {None: None, "span": "DecodeSpan", "decode": "Decode", "gather": "Gather"}
    p.check(row.get("subject") == expect[choice], "subject method")
    step = env.get("TL_MERGE_STEP", "") if merge else ""
    p.check(row.get("step", "").lower() == step, "jump method")
    p.check(("fence" in row) == ("TL_MERGE_SIP" in env and merge), "fence request")
    expected = env.get("TL_IRI_IN") if row["case"].startswith("types") else None
    p.check(row.get("iri") == {None:None, "ids":"ids", "ordered":"iri-in-ordered",
                               "postings":"iri-in-postings"}[expected], "seed method")
    if expected:
        p.check(int(row["selected"]) == n, "seed cardinality")
    if not choice:
        return
    nums = {k:int(v) for k,v in row.items() if isinstance(v,str) and v.isdecimal()}
    p.check(nums["frames"] == nums["selected_blocks"] == nums["projected"] + nums["decoded"]
            and nums["frames"] <= nums["considered"] and nums["gathered"] <= nums["emitted"] == n
            and nums["decoded_rows"] == nums["decoded"] * 256 and nums["declined"] == 0
            and nums["accepted"] == (n+8191)//8192, "subject frame accounting")
    if choice == "gather":
        p.check(nums["projected"] > 0 and nums["gathered"] > 0, "no projection observed")
    else:
        p.check(nums["projected"] == nums["gathered"] == 0, "unexpected projection")


def verify(data):
    header,*body=data.decode("ascii").splitlines()
    p.check(header.split("\t")==FIELDS,"route columns")
    records,normalized=[],[]
    for (panel,arm,case,env),line in zip(assignments(),body,strict=True):
        row={k:None if v=="-" else v for k,v in zip(FIELDS,line.split("\t"),strict=True)}
        activation=markers(row)
        n=sum(int(r["products"]["value"]) for r in p.oracle(case))
        access="cursor" if case=="types3" or (case=="types4" and env.get("TL_IRI_IN")=="postings") else "merge"
        expected=dict(panel=panel,arm=arm,case=case,producer=access,producer_in=n,producer_out=n,
                      explain_sha=c.digest(row["explain_sha"]), **parse(activation))
        constraints(expected, env, n)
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
