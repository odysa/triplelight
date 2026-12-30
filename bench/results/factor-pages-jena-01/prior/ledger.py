"""Compact projection from the two published ledger formats. No worker launch."""
import argparse
from collections import Counter
import gzip
from itertools import product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof import HERE, VARS, P, PAGES, compact, digest, expected_body, need, prepare, unique

ARCHIVES = {
    "mix": "815cbe93397074d6d7555422568b655773aabce8723eed8319f417fb142d6cde",
    "dual": "e234f8cf2567e278c396c3421d03095861c2b76684d02a0d770f63b909c0a6a7",
}
PANELS = {
    "mix": (range(13), "stock off rank on adaptive profile suffix".split(), range(3)),
    "dual": ([1,7,12], "off rank profile suffix inc_off inc_rank inc_profile inc_suffix inc_weighted inc_sparse".split(), [0]),
}
APIS = ("ids","owned","http")


def direction(rows):
    body = expected_body(rows)
    return dict(order=digest(compact(rows)), bag=digest(compact(sorted(rows))),
                rows=len(rows), bytes=len(body), body=digest(body))


def fact(index, item):
    return "\t".join(map(str, [index, *(item[k] for k in ("body","bytes","rows","order","bag"))]))


def query(case):
    q = "106" if case["id"] == "155" else "279"
    text = "SELECT * WHERE { ?x1 <"+P+"106> ?x2 . ?x3 <"+P+q+"> ?x2 .  }"
    return (text + " LIMIT 127 OFFSET " + str(case["offset"])).encode()


def project(pages, data, pin):
    need(digest(data) == pin, "ledger digest")
    obj = json.loads(gzip.decompress(data), object_pairs_hook=unique)
    need(obj["trusted"] is True and obj["receipts"]["pages_sha"] == PAGES, "rank reference")
    records, observed = [], {}
    expected = [[direction(p["rows"]) for p in c["pages"]] for c in pages]
    for c, listed, choices in zip(pages, obj["cases"], expected, strict=True):
        keys = {k:c[k] for k in ("id","offset","limit")}
        keys["orientations"] = [{k:d[k] for k in ("rows","order","bag")} for d in choices]
        need(keys == listed, "registered orientations")
    counts = Counter()
    for slot,w in enumerate(obj["workers"]):
        job = w["job"]
        i = job["case"]
        need(type(i) is int and 0 <= i < 13 and job["slot"] == slot, "worker identity")
        need(job["sent"] == digest(query(pages[i])) and job["api"] in APIS, "request digest")
        need(len(w["details"]) == job["calls"] and job["warmup"] == 0, "call schedule")
        statuses = ""
        for index,detail in enumerate(w["details"]):
            status = detail["status"]
            need(detail["valid"] is (status == "ok") and detail["index"] == index, "status")
            counts[status] += 1
            if status != "ok":
                statuses += {"unissued":"-", "memory_limit":"m"}.get(status,"?")
                continue
            choices = expected[i]
            roles = [k for k,d in enumerate(choices) if detail["body"] == d["body"]]
            bags = [k for k,d in enumerate(choices) if detail["bag"] == d["bag"]]
            need(roles and detail["roles"] == roles and detail["bag_roles"] == bags, "physical direction")
            need(detail["columns"] == VARS and all(detail[k]==v for k,v in choices[roles[0]].items()), "term commitment")
            actual = fact(i, detail)
            if pin in ARCHIVES.values():
                need(observed.setdefault(i,actual)==actual, "historical answer drift")
            statuses += "+"
        records.append("\t".join(map(str,[slot,job["api"],job["arm"],job["phase"],job["block"],i,statuses])))
    need(counts["ok"] > 0, "no answers")
    return records, observed, counts


def audit(pages, evidence, schedule):
    claims = {}
    for line in evidence.splitlines():
        i = int(line.split("\t")[0])
        need(0 <= i < 13 and i not in claims, "claim key")
        matching = [p["page_first"] for p in pages[i]["pages"] if fact(i, direction(p["rows"])) == line]
        need(matching, "body, length, ordered or bag digest")
        claims[i] = matching
    need(len(claims)==13, "case coverage")
    pool, expected = {}, set()
    for panel,(cases,arms,blocks) in PANELS.items():
        expected.update(product([panel],APIS,arms,cases,blocks))
        pool[panel] = Counter()
    slots = Counter()
    for line in schedule.splitlines():
        tag,slot,api,arm,phase,block,index,status = line.split("\t")
        i, b = int(index), int(block)
        key = (tag,api,arm,i,b)
        need(key in expected and int(slot)==slots[tag], "duplicate or missing worker")
        expected.remove(key)
        slots[tag] += 1
        need(phase==("diag" if b==0 else "timed") and len(status)==(1 if b==0 else 4), "phase")
        need(set(status) <= set("+m-") and i in claims, "status")
        count = pool[tag]
        count["calls"] += len(status)
        count["memory_limit"] += status.count("m")
        count["unissued"] += status.count("-")
        count["ok"] += status.count("+")
        count[phase+"_ok"] += status.count("+")
        count[api+"_ok"] += status.count("+")
        count["rows"] += len(pages[i]["pages"][0]["rows"]) * status.count("+")
    need(not expected, "incomplete enrollment")
    for tag, record in pool.items():
        record["workers"] = slots[tag]
    return pool


def compare(data, pin):
    pages,_,_ = prepare()
    records, observed, counts = project(pages,data,pin)
    tag = next((k for k,v in ARCHIVES.items() if v==pin), None)
    if tag:
        lines = [r.split("\t",1)[1] for r in (HERE/"jobs.tsv").read_text().splitlines() if r.startswith(tag+"\t")]
        need(records == lines, "historical jobs")
        facts = set((HERE/"bodies.tsv").read_text().splitlines())
        need(set(observed.values()) <= facts, "historical body commitment")
    print(json.dumps({"calls":counts,"registered_archive":tag},sort_keys=True))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--sha256", required=True)
    args=p.parse_args()
    compare(args.archive.read_bytes(),args.sha256)
