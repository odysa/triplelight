"""Verify paired counts against the profiles855 and wave848 controls."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
SIZES = [4,16,64,256,1024]
P = [106,279]
F = ("outer target inner blocks rows slots labels guards mass all_blocks all_slots all_mass cuts "
     "positive_intervals covered identified fixed_keys all_with_key ambiguity_runs entry_intervals "
     "entry_mass first first_runs first_key first_positive row_starts interior joint_all joint_cuts "
     "joint_cover joint_identified gain_blocks full_mass_blocks zero_blocks first_min entry_min "
     "max_entry max_first first_ambiguous first_singleton max_choices first_labels first_width "
     "first_pruned_blocks first_improved_blocks").split()


def need(v,msg):
    if not v:
        raise ValueError(msg)


def parse(path,fields=None):
    with path.open(encoding="ascii",newline="") as src:
        reader=csv.DictReader(src,delimiter="\t")
        need(fields is None or reader.fieldnames==fields, "header")
        for row in reader:
            need(None not in row and None not in row.values(),"partial row")
            yield row


def references():
    path=ROOT/"data"/"all-cuts.tsv"
    need(hashlib.sha256(path.read_bytes()).hexdigest()==
         "f4b993fa4b5f638808056ccf68e37f24cf223cadf246c39033f20a439303b6bd", "whole-profile pin")
    refs={}
    for r in parse(path):
        key=(int(r["outer"]),int(r["target"]),r["profile"])
        need(key not in refs,"repeated baseline")
        refs[key]=r
    need(len(refs)==30,"baseline length")
    return refs


def queries(path):
    supplied=json.loads((ROOT/"data"/"replay.json").read_text(encoding="ascii"))
    source=json.loads((ROOT/"data"/"receipt.json").read_text(encoding="ascii"))
    need(supplied["sha256"]==source["sha256"], "witness digest")
    originals=defaultdict(dict)
    for line in (ROOT/"data"/"ranks.tsv").read_text(encoding="ascii").splitlines():
        tag,p,q,k,v,*tail=line.split("\t")
        key=int(p),int(q)
        need(tag=="owner" and int(k) not in originals[key],"raw duplicate")
        originals[key][int(k)]=(v=="end")
    need(len(originals)==len(supplied["pairs"])==4,"request groups")
    for (p,q),seq in originals.items():
        ref=supplied["pairs"][f"{p}-{q}"]
        need(len(seq)==ref["offsets"] and sum(seq.values())==ref["exhausted"],"request shape")
        need(all((rank>=ref["total"])==exhausted for rank,exhausted in seq.items()),"sentinel rank")
    observed=defaultdict(dict)
    labels=["whole","first","head","inside"]
    allowed={f"{kind}-{suffix}" for kind in labels for suffix in ["key","pair"]}|{"ambiguous","end"}
    for r in parse(path,["outer","target","inner","rank","status"]):
        p,t,q,k=(int(r[f]) for f in ("outer","target","inner","rank"))
        verdict=r["status"]
        need(verdict in allowed and k not in observed[p,t,q],"repeated or malformed receipt")
        need((verdict=="end")==originals[p,q][k],"sentinel drift")
        observed[p,t,q][k]=verdict
    totals={}
    need(len(observed)==20,"receipt count")
    for (p,t,q),entries in observed.items():
        need(t in SIZES and set(entries)==set(originals[p,q]),"missing request")
        counts=Counter(entries.values())
        need(counts["end"]==2,"missing sentinels")
        totals[p,t,q]=dict(sorted(counts.items()))
    return totals


def price(entries,positive,maximum):
    """Marginal price of minima only, conditioned on a run directory."""
    need((positive>0)==(maximum>0),"inconsistent maximum")
    if not entries or not positive:
        return dict(count=entries,width=0,dense=32,sparse=32,best=32)
    w=maximum.bit_length()
    dense=32+8*((entries*w+63)//64)
    sparse=32+8*((entries+63)//64)+4*((entries+511)//512)+8*((positive*w+63)//64)
    return dict(count=entries,width=w,dense=dense,sparse=sparse,best=min(dense,sparse))


def report(census,receipts):
    base=references()
    cases=queries(receipts)
    records=[]
    seen=set()
    shape={}
    for row in parse(census,F):
        r={k:int(v) for k,v in row.items()}
        need(min(r.values())>=0,"negative count")
        p,t,q=(r[k] for k in ["outer","target","inner"])
        need((p,t,q) not in seen,"duplicate record")
        seen.add((p,t,q))
        ref=base[p,t,str(q)]
        both=base[p,t,"both"]
        for name,field in [("blocks","blocks"),("slots","slots"),("mass","mass"+str(q)),
                           ("all_slots","exact_slots"),("all_blocks","exact_blocks"),
                           ("all_mass","exact_mass"+str(q))]:
            need(r[name]==int(ref[field]),f"old/new mismatch {p}/{t}/{q}/{name}")
        need(r["joint_all"]==int(both["exact_mass"+str(q)]),"joint baseline")
        invariant=tuple(r[k] for k in ("blocks","rows","slots","labels","guards","fixed_keys","joint_cuts"))
        need(shape.setdefault((p,t),invariant)==invariant,"weight-independent shape")
        total=r["mass"]
        add=r["covered"]-r["all_mass"]
        rem=r["blocks"]-r["all_blocks"]
        need(add==r["first"]+r["row_starts"]+r["interior"],"head split")
        need(r["all_mass"]<=r["covered"]<=total and not r["full_mass_blocks"],"coverage")
        need(r["all_with_key"]<=r["identified"]<=r["covered"]-r["entry_mass"],"key")
        need(r["first_min"]<=r["first"]<=add,"first")
        need(r["entry_min"]<=r["entry_mass"]<=add,"entry")
        need(r["first_runs"]<=min(r["first"],r["entry_mass"]),"entry overlap")
        need(r["first_key"]<=r["first"]-r["first_runs"],"fixed entry")
        need(r["joint_all"]<=r["joint_cover"]<=r["covered"],"joint")
        need(r["joint_identified"]<=min(r["joint_cover"],r["identified"]),"joint key")
        need(r["first_positive"]<=r["gain_blocks"]<=rem<=r["ambiguity_runs"],"gain events")
        need(r["entry_intervals"]<=r["ambiguity_runs"]<=r["slots"]-r["cuts"],"runs")
        need(r["joint_cuts"]<=r["cuts"]<=r["slots"],"cuts")
        need(r["first_labels"]<=r["first_width"] and r["guards"]<=r["slots"]+r["labels"],"space")
        need(r["first_improved_blocks"]<=r["first_pruned_blocks"]<=rem,"support")
        pct=lambda x:round(100*x/total,7)
        pctadd=lambda x:round(100*x/add,7) if add else 0
        stats=dict(total=total,baseline=pct(r["all_mass"]),address=pct(r["covered"]),
                   key=pct(r["identified"]),gain_pp=pct(add),
                   joint_address=pct(r["joint_cover"]),first_pp=pct(r["first"]),
                   first_min_pp=pct(r["first_min"]),entry_pp=pct(r["entry_mass"]),
                   first_share=pctadd(r["first"]),heads_share=pctadd(r["row_starts"]),
                   interior_share=pctadd(r["interior"]),entry_share=pctadd(r["entry_mass"]),
                   gain=add,first_min=r["first_min"],first=r["first"],head=r["row_starts"],inside=r["interior"],
                   entry=r["entry_mass"],first_entry=r["first_runs"],entry_min=r["entry_min"],
                   first_key=r["first_key"],before_entry=pct(r["covered"]-r["entry_mass"]))
        records.append(dict(outer=p,target=t,inner=q,coverage=stats,
                            price_entries=price(r["ambiguity_runs"],r["entry_intervals"],r["max_entry"]),
                            price_first=price(rem,r["first_positive"],r["max_first"]),
                            requests=cases[p,t,q]))
    need(seen==set(cases),"cell count")
    return records


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("census",type=Path)
    ap.add_argument("receipts",type=Path)
    a=ap.parse_args()
    print(json.dumps(report(a.census,a.receipts),indent=2,sort_keys=True))
