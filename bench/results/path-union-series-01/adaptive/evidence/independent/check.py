"""Check the registered six-arm graph matrix without invoking any engine."""

import argparse
import csv
import gzip
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from truth import (HERE, MATRIX, SUITE, SLICES, answer, digest, file_hash, generate, need,
                   parse, score, solve, validate, wire, witness_bytes)

REGISTRATION = "ee42b140c5a727b92159eb97966bcdb6c9e06c72e51fc6405c9d056fd791f7f0"


def enrollment():
    path = HERE/"registration.json"
    need(file_hash(path) == REGISTRATION, "enrollment commitment")
    return one(path)


PACKETS = {
    "small": "649cfbb981df0be69ce72e730080c4b1af3649e2ccb0de6c8c2197a6d369a897",
    "expanded": "2c27e361bc985909332b6e55e9e3b4be74eee2277809e801bd4dfc618aa99a70",
    "control": "546cb84129216a9155a724a90d01e31c786cb00228d82910a3cb5490bd35386f",
}
MATCH = dict(small="small", expanded="expanded", control32="control", pressure32="control")
ORDER = ("SUAPBC", "UPSCAB", "PCUBSA", "CBPAUS", "BACSPU", "ASBUCP")
PROFILES = ("small", "expanded", "control32", "pressure32", "control40", "pressure40",
            "boundary64", "boundary2", "boundary1", "guard1")


def compressed(path, limit=4 << 20):
    with gzip.open(path, "rb") as src:
        data = src.read(limit + 1)
    need(len(data) <= limit, "oversized packet")
    return data


def one(path):
    need(path.is_file() and not path.is_symlink(), "missing regular file")
    data = path.read_bytes()
    obj = parse(data)
    need(wire(obj) == data, "noncanonical JSON")
    return obj


def profiles():
    path = HERE/"profiles.tsv"
    need(file_hash(path) == MATRIX, "matrix changed")
    with path.open() as src:
        rows = list(csv.DictReader(src, delimiter="\t"))
    need(tuple(p["name"] for p in rows) == PROFILES, "profile order")
    for row in rows:
        for k in ("scale", "pressure", "boundary_depth", "memory_mib", "cycles", "triples", "cases", "assigned"):
            row[k] = int(row[k])
    return rows


def jena(packet, profile, cases, expected, orders):
    """Exact input joins only. Re-read every historical SRJ and re-evaluate typed answers."""
    path = HERE/"arq"/(packet+"-01.json.gz")
    need(file_hash(path) == PACKETS[packet], "historical packet changed")
    original = parse(compressed(path))
    files = {k: v.encode() for k, v in original["files"].items()}
    context = parse(files.pop("context.json"))
    need(context["verified_after"] is True and original["rc"] == context["exit"] == 0
         and context["runtime"]["same_jdk"] is True, "reference runtime")
    inputs = dict(graph=profile["graph_sha256"], bundle=profile["cases_sha256"],
                  pressure=profile["pressure"], scale=profile["scale"], triples=profile["triples"],
                  mode="strict", queries={k: digest(c["query"].encode()) for k, c in cases.items()})
    need(wire(context["inputs"]) == wire(inputs), "Jena input mismatch")
    need({k: digest(v) for k, v in files.items()} == context["receipts"], "reference receipt drift")
    records = [line.split("\t") for line in files.pop("ledger.tsv").decode("ascii").splitlines()]
    need(records[0] == ["engine", "5.4.0", "21", "1", "true"]
         and records[1] == ["graph", inputs["graph"], str(inputs["triples"]), "0"]
         and records[-1] == ["end", "0"], "reference ledger")
    results = {}
    for record, key in zip(records[2:-1], sorted(cases), strict=True):
        raw = files.pop("bodies/"+key+".srj")
        need(record == ["query", key, inputs["queries"][key], "ok", digest(raw), str(len(raw)), "-"],
             "Jena bytes")
        results[key] = score(key, answer(raw), expected, orders)
        need(results[key]["legal"], "Jena disagreement")
    need(set(files) == {"java.stderr"}, "reference membership")
    return results


def schedule(profile, cases):
    jobs = []
    selected = [name for name, case in cases.items() if case["group"]]
    for block in range(1 + 6 * profile["cycles"]):
        if block:
            arms = ORDER[(block-1) % 6]
            salt = f"union-return-342-v1:{(block-1)//2}:"
            keys = sorted(selected, key=lambda k: digest((salt+k).encode()), reverse=block % 2 == 0)
        else:
            arms, keys = "SPUBCA", sorted(cases)
        for api in (("ids", "http") if block % 2 else ("http", "ids")):
            for arm in (arms if api == "ids" else arms[::-1]):
                jobs.append(dict(name=f"{len(jobs)+1:03d}", block=block, api=api, arm=arm, order=keys))
    count = sum(len(j["order"]) * (2 if j["block"] else 1) for j in jobs)
    need(count == profile["assigned"], "unexpected assignment")
    return jobs


def check_plan(plan, profile, jobs):
    config = {k: profile[k] for k in ("cycles", "memory_mib", "scale", "pressure", "boundary_depth")}
    config.update(timeout=10, cache_mib=32, threads=1)
    need(plan["version"] == "union-return-348-v1" and plan["kit"]["suite.py"] == SUITE
         and plan["kit"]["profiles.tsv"] == MATRIX, "wrong registration version")
    need(wire(config) == wire(plan["config"]) and wire(jobs) == wire(plan["schedule"]), "job or profile drift")
    need(plan["graph"] == profile["graph_sha256"] and plan["cases"] == profile["cases_sha256"]
         and plan["triples"] == profile["triples"] and plan["assigned"] == profile["assigned"]
         and plan["rows"] == 100000 and plan["bytes"] == 32 << 20, "plan dimensions")
    for api in ("ids", "http"):
        stock, patch = [plan["binaries"][name][api]["sha"] for name in ("stock", "patch")]
        need(stock != patch and all(re.fullmatch("[a-f0-9]{64}", x) for x in (stock, patch)), "binary pins")


def registration_index(path, pin):
    if path is None:
        need(pin is None, "index path required")
        return None
    need(pin == file_hash(path) == enrollment()["index"], "registration index pin")
    fields = {}
    for line in path.read_text().splitlines():
        sha, name = line.split("  ", 1)
        name = name.removeprefix("./")
        need(re.fullmatch("[a-f0-9]{64}", sha) and name not in fields, "registration index fields")
        fields[name] = sha
    return fields


def panels(registration=None, index=None):
    need(registration is not None or index is None, "registration path required")
    checked = {}
    signatures = set()
    registered = enrollment()
    for profile in profiles():
        name = profile["name"]
        key = (profile["graph_sha256"], profile["cases_sha256"])
        plan = None
        if registration is not None:
            root = registration/name
            pin = (root/"pin").read_bytes()
            plan = one(root/"plan/plan.json")
            need(pin == (digest(wire(plan))+"\n").encode(), "plan pin")
            need(registered["plans"][name] == digest(wire(plan)), "wrong enrolled plan")
            signatures.add(digest(wire(plan["binaries"])))
            need(len(signatures) == 1, "inconsistent binaries")
            data = (root/"plan/graph.nt").read_bytes()
            cases = one(root/"plan/cases.json")
            validate(profile, data, cases)
            if index is not None:
                entries = {"pin": digest(pin), "plan/plan.json": digest(wire(plan)),
                           "plan/graph.nt": digest(data), "plan/cases.json": digest(wire(cases))}
                need(all(index[name+"/"+k] == v for k, v in entries.items()), "registration index mismatch")
        elif key not in checked:
            data, cases = generate(profile)
        if key not in checked:
            expected, orders, witnesses = solve(data, cases, profile["pressure"], profile["boundary_depth"])
            checked[key] = cases, expected, orders, witnesses
        data = None
        cases, expected, orders, witnesses = checked[key]
        ref = MATCH.get(name)
        references = jena(ref, profile, cases, expected, orders) if ref else {}
        jobs = schedule(profile, cases)
        if plan:
            check_plan(plan, profile, jobs)
        yield profile, cases, expected, orders, witnesses, references, jobs, plan


def preflight(registration=None, index=None):
    graphs = {}
    rows = []
    for p, cases, expected, orders, witnesses, refs, jobs, _ in panels(registration, index):
        graph = p["graph_sha256"]
        packet = MATCH.get(p["name"])
        rows.append(dict(profile=p["name"], graph=graph, jobs=len(jobs), schedule=digest(wire(jobs)),
                         assigned=p["assigned"], jena_cases=len(refs), arq_packet=PACKETS.get(packet)))
        if graph not in graphs:
            commitments = {k: score(k, vals, expected, orders) for k, vals in expected.items()}
            graphs[graph] = dict(cases=p["cases_sha256"], count=len(cases), return_rows=sum(map(len, expected.values())),
                                 contracts=len(orders), witnesses=witnesses, answers=digest(wire(commitments)),
                                 references=digest(wire(refs)) if refs else None,
                                 arq_alternate_orders=[k for k, r in refs.items() if not r["registered"]])
    need(len(graphs) == 6 and sum(p["jobs"] for p in rows) == 408
         and sum(p["assigned"] for p in rows) == 8760, "matrix coverage")
    for depth in (2, 256, 8194):
        need(compressed(HERE/"paths"/f"depth-{depth}.tsv.gz") == witness_bytes(depth), "path certificate")
    return dict(profiles=rows, graphs=graphs, registration=enrollment()["index"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registration", type=Path)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--index-sha256")
    args = parser.parse_args()
    index = registration_index(args.index, args.index_sha256)
    sys.stdout.buffer.write(wire(preflight(args.registration, index)))


if __name__ == "__main__":
    main()
