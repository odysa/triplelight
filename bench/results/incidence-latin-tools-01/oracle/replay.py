"""Offline transcript verification. Does not open the database or launch the worker."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import reference as r


def check(root,pin):
    receipt=root/"receipt.json"
    r.need(r.digest(receipt)==pin,"control receipt pin")
    rec=json.loads(receipt.read_bytes(),object_pairs_hook=r.unique)
    r.need(rec["ok"] is True and rec["version"]=="v5-rank-proof-01" and rec["exit"]==0 and
           rec["child_peak_rss_bytes"]>0,"failed worker")
    names={"launch.json","input.tsv","raw.tsv","worker.stderr","ids.json","pages.json",
           "stats.json","expanded.json"}
    r.need(set(rec["files"])==names,"artifact inventory")
    for name in names:
        path=root/name
        r.need(path.is_file() and path.resolve()==path and r.digest(path)==rec["files"][name],
               "changed artifact "+name)
    r.need(rec["files"]["launch.json"]==rec["launch"] and not (root/"worker.stderr").stat().st_size,
           "launch or stderr")
    plan=json.loads((root/"launch.json").read_bytes(),object_pairs_hook=r.unique)
    r.need(plan["source"]==r.digest(r.HERE/"reference.py") and plan["registration"]==r.PIN and
           r.digest(r.HERE/"graph.json")==r.PIN, "wrong decoder or registration")
    files=json.loads((r.HERE/"graph.json").read_bytes())["files"]
    r.need(set(plan["inventory"])==set(files) and
           all(plan["inventory"][k][2]==v["size"] for k,v in files.items()), "wrong file set")
    hashed=plan["sha256"]
    r.need(set(hashed) in (set(files),{"MANIFEST"}) and
           all(value==files[name]["sha256"] for name,value in hashed.items()), "source commitments")
    r.need(len(plan["argv"])==2 or (len(plan["argv"])==3 and plan["argv"][2]=="--wraps"),"worker flags")
    wraps=len(plan["argv"])==3
    seq=r.cases(r.wire(plan["cases"]),wraps)
    r.need((root/"input.tsv").read_bytes()==r.request(seq),"different request")
    answers=r.parse((root/"raw.tsv").read_bytes(),seq,wraps)
    for name,out in answers.items():
        r.need((root/name).read_bytes()==r.wire(out),"different output "+name)
    return answers["stats.json"]


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("capture",type=Path)
    cli.add_argument("receipt_sha256")
    a=cli.parse_args()
    result=check(a.capture.resolve(strict=True),a.receipt_sha256)
    print("verified",result["cases"],"cases",result["projected_rows"],"rows over both orientations")
