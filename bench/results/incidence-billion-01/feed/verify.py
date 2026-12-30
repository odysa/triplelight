"""Verify a feed report, optional consumer digest, peer order and independent P106/P279 slices."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


GRAPH=1_253_567_798
CALIBRATE={"P106":8_531_447,"P279":3_127_958}
MANIFEST="6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202"


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def unique(items):
    obj=dict(items)
    require(len(items)==len(obj),"duplicate JSON key")
    return obj


def read(path):
    return json.loads(path.read_bytes(),object_pairs_hook=unique)


def sink(stream):
    n=0
    h=hashlib.sha256()
    while True:
        chunk=stream.read(1<<20)
        if not chunk:
            break
        h.update(chunk)
        n+=len(chunk)
    require(n and n%24==0,"empty or partial record")
    return dict(rows=n//24,bytes=n,sha256=h.hexdigest())


def counters(d):
    n=d["rows"]
    require(type(n) is int and 1<=n<=GRAPH and n==d["checksum_rows"] and d["bytes"]==n*24,
            "row or byte count")
    require(re.fullmatch("[0-9a-f]{64}",d["sha256"]) and
            all(re.fullmatch("[0-9a-f]{16}",d[k]) for k in ("sum64","xor64")),"digest spelling")


def check(doc):
    require(doc["ok"] is True and doc["version"]=="v5-fullfeed-01" and doc["manifest_sha256"]==MANIFEST,
            "unsuccessful feed or wrong graph")
    order,scope=doc["order"],doc["scope"]
    require(order in ("PSO","POS","SPO","OSP") and scope in ("full","P106+P279"),"scope or order")
    require(doc["elapsed_ns"]>0 and doc["batches"]>0 and doc["graph_rows"]==GRAPH,"incomplete run")
    n=GRAPH if scope=="full" else sum(CALIBRATE.values())
    grouped=order.startswith("P")
    require(doc["rows"]==n and doc["scanned_rows"]==(n if grouped else GRAPH),"wrong population")
    counters(doc)
    preds=doc["predicates"]
    require(doc["predicate_count"]==len(preds) and doc["predicate_checksum_rows"]==(n if grouped else 0),
            "predicate counts")
    for name,count in CALIBRATE.items():
        key=doc[name]["id"]
        require(doc[name]["rows"]==count and str(int(key))==key and int(key)>>60==1,"wrong direct property")
        if grouped:
            require(preds[key]["rows"]==count,"wrong direct property group")
    require(int(doc["P106"]["id"])<int(doc["P279"]["id"]),"calibration order")
    if not grouped:
        require(not preds and doc["largest_predicate"] is None,"spurious predicate groups")
        return doc
    rows=total=xor=0
    for k,p in preds.items():
        counters(p)
        require(str(int(k))==k and int(k)>>60==1 and 1<=p["groups"]<=p["rows"] and
                1<=p["max_degree"]<=p["rows"] and p["groups"]*p["max_degree"]>=p["rows"],
                "invalid predicate statistics")
        rows+=p["rows"]
        total+=int(p["sum64"],16)
        xor^=int(p["xor64"],16)
    require(rows==n and total%(1<<64)==int(doc["sum64"],16) and xor==int(doc["xor64"],16),
            "predicate checksum mismatch")
    leader=min(preds,key=lambda k:(-preds[k]["rows"],int(k)))
    require(doc["largest_predicate"]==dict(id=leader,rows=preds[leader]["rows"]),"wrong leader")
    return doc


def compare(doc,peer):
    require(all(doc[k]==peer[k] for k in ("scope","rows","sum64","xor64","P106","P279")),
            "different order-independent counters")
    if doc["order"]==peer["order"]:
        require(doc["sha256"]==peer["sha256"] and doc["predicates"]==peer["predicates"],
                "same-order discrepancy")
    if doc["predicates"] and peer["predicates"]:
        x,y=doc["predicates"],peer["predicates"]
        require(x.keys()==y.keys() and all(x[k][field]==y[k][field] for k in x
                                            for field in ("rows","sum64","xor64")),
                "different predicate counters")


def slices(doc,proof):
    require(doc["order"] in ("PSO","POS") and proof["triples"]==GRAPH,"expected PSO/POS and V5 proof")
    key=doc["order"].lower()+"_sha256"
    require(len(proof["relations"])==2,"expected two reference slices")
    for name,item in zip(CALIBRATE,proof["relations"]):
        k=doc[name]["id"]
        require(k==str(item["predicate"]) and item["edges"]==CALIBRATE[name] and
                doc["predicates"][k]["sha256"]==item[key],"different calibration stream")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path,nargs="?")
    parser.add_argument("--sink",action="store_true",help="hash and count stdin through EOF")
    parser.add_argument("--consumer",type=Path,help="JSON from --sink or equivalent")
    parser.add_argument("--peer",type=Path,help="another fullfeed report, same scope")
    parser.add_argument("--proof",type=Path,help="stats.json from realproof606")
    a=parser.parse_args()
    if a.sink:
        require(not any((a.report,a.consumer,a.peer,a.proof)),"--sink must run alone")
        print(json.dumps(sink(sys.stdin.buffer),sort_keys=True,separators=(",",":")))
        return
    require(a.report is not None,"expected report")
    doc=check(read(a.report))
    if a.consumer:
        consumer=read(a.consumer)
        require(all(consumer[k]==doc[k] for k in ("rows","bytes","sha256")),"consumer differs")
    if a.peer:
        compare(doc,check(read(a.peer)))
    if a.proof:
        slices(doc,read(a.proof))
    print(doc["order"],doc["scope"],doc["rows"],doc["sha256"])


if __name__=="__main__":
    main()
