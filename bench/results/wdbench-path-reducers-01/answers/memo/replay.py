"""Replay redacted path-processor evidence against the separate stock answer ledger."""

from hashlib import sha256
from pathlib import Path
import argparse
import json
import sys

HERE = Path(__file__).resolve().parent
FIRST = dict(expected_classes=7, produced_classes=8, unlisted=["Smoke194.class"],
             missing=[], phase="class_inventory", issued=0, assignments=4)
METRICS = ("executors paths stars declines class_bound taxonomy_bound hits misses miss_one "
           "checked reused_zero reused_one occupied replacements conflicts")
FAILURES = set(("unissued interrupted timeout exchange_deadline startup_deadline exit_deadline "
                "late_exit worker_exit worker_failure reader_or_proof_refusal mismatch "
                "oversized_rows oversized_bytes syntax error io_error").split())


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def same(a,b):
    return json.dumps(a,sort_keys=True) == json.dumps(b,sort_keys=True)


def meter(v, d, i):
    """Only hits beyond the first observed hit of each polarity skip a grounded traversal."""
    v.exact(d, METRICS)
    need(all(map(v.natural,d.values())), "invalid counters")
    need(d["executors"] and d["stars"] <= d["paths"] and d["conflicts"] == 0, "executor")
    hits, misses, one = d["hits"], d["misses"], d["miss_one"]
    zero, yes = d["reused_zero"], d["reused_one"]
    need(hits + misses == d["class_bound"] + d["taxonomy_bound"], "grounded requests")
    need(not (hits or misses or d["declines"]) or d["stars"], "bypassed operator")
    need(misses == d["occupied"] + d["replacements"] and d["occupied"] <= 65536
         and bool(misses) == bool(d["occupied"]) and one <= misses, "slot accounting")
    need(hits == zero + yes + d["checked"] and bool(hits) == bool(d["checked"])
         and d["checked"] <= (one>0) + (misses>one), "rechecked hits")
    need((not zero or misses>one) and (not yes or one)
         and (zero>0) + (yes>0) <= d["checked"], "unproved polarity")
    need(not d["class_bound" if i==2 else "taxonomy_bound"], "unexpected predicate")
    if i == 1:
        need(not d["paths"], "path-free control")
    if i == -1:
        need(zero and yes and d["replacements"], "synthetic control")
    return zero + yes


def method(v, study, arm, expected, prior):
    v.exact(study, "arm integrity issue canary records")
    need(study["arm"] == arm, "wrong method order")
    memo = arm == "raw-memo"
    issue = study["issue"]
    need(issue in (None,"preflight","compile","smoke","acquisition","postflight")
         and study["integrity"] is (issue is None), "invalid custody")
    if not memo:
        need(issue not in ("compile","smoke") and study["canary"] is None, "mixed arm")
    elif study["canary"] is not None:
        need(issue not in ("compile","smoke"), "contradictory canary")
        meter(v, study["canary"], -1)
    else:
        need(issue in ("preflight","compile","smoke"), "missing canary")
    rows = study["records"]
    need(type(rows) is list and len(rows)==4, "four assignments required")
    stopped = issue in ("preflight","compile","smoke")
    controls = True
    skips = None
    for i,(row,key) in enumerate(zip(rows,v.ORDER,strict=True)):
        need(type(row) is dict and row.get("case")==key, "wrong case order")
        status = row.get("status")
        need(type(status) is str and (status=="match" or status in FAILURES), "status")
        if stopped or (i>=2 and not controls):
            need(status=="unissued", "control or stop violation")
        elif status=="unissued":
            need(issue=="acquisition", "skipped job")
        stopped |= status=="unissued"
        if status=="match":
            if memo:
                count = meter(v,row.get("memo"),i)
                if i==3:
                    skips = count
            else:
                need("memo" not in row, "memo on equivalent")
            v.proof({k:x for k,x in row.items() if k!="memo"},expected[key],v.WIDTH[i])
            if i<3:
                need(same(prior[i]["structure"],row["structure"]), "repeated shape conflict")
        else:
            v.exact(row, "case status")
            if i<3:
                controls = False
    matched = study["integrity"] and controls and rows[3]["status"]=="match"
    return dict(arm=arm,processor="modified" if memo else "stock",
                target_request="original" if memo else "equivalent", integrity=study["integrity"],
                issue=issue, controls_passed=controls, outcomes=[x["status"] for x in rows],
                method_match=matched, skipped_grounded_calls=skips if matched else None,
                reuse_demonstrated=bool(memo and matched and skips), added_stock_cases=0)


def score(v, expected, first, second, doc, pins):
    v.exact(doc, "format parents first_attempt graph_triples timeout_s methods")
    need(doc["format"]=="path-processor-supplement-v1" and same(doc["parents"],pins), "parent pins")
    need(same(doc["first_attempt"],FIRST), "missing inventory refusal")
    need(same(doc["graph_triples"],v.TRIPLES) and same(doc["timeout_s"],1800), "method budget")
    base = v.reconcile(expected, first, second)
    for parent in (first,second):
        need(parent is not None and all(x["status"]=="match" for x in parent["records"][:3])
             and parent["records"][3]["status"] in ("timeout","exchange_deadline"), "stock dispositions")
    need(base["direct_queries"]==5 and base["panel_queries"]==6 and not base["conflicts"], "stock coverage")
    studies = doc["methods"]
    need(type(studies) is list and len(studies) in (1,2), "method count")
    arms = ("raw-memo","equivalent")[:len(studies)]
    public = [method(v,s,arm,expected,first["records"]) for s,arm in zip(studies,arms,strict=True)]
    target_mismatch = any(x["outcomes"][-1]=="mismatch" for x in public)
    return dict(target_mismatch_observed=target_mismatch, stock_direct=base["direct_queries"], panel=base["panel_queries"],
                stock_rows=base["direct_rows"], stock_target=[s["records"][-1]["status"] for s in (first,second)],
                first_attempt=FIRST, methods=public)


def parents(v, directory):
    paths = [directory/n for n in ("followup.json","extension.json")]
    docs = [v.receipt(path) for path in paths]
    need(all(docs),"missing stock receipts")
    return docs, [sha256(path.read_bytes()).hexdigest() for path in paths]


def verify(v, repo, directory, file):
    old,pins = parents(v,directory)
    return score(v,v.history(repo),*old,v.receipt(file),pins)


if __name__=="__main__":
    sys.path.insert(0,str(HERE.parent))
    import verify as stock
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo",type=Path,default=stock.REPO)
    result = verify(stock,parser.parse_args().repo,HERE.parent,HERE/"supplement.json")
    print(json.dumps(result,sort_keys=True))
