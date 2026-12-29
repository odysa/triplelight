"""Check the registered six-arm graph matrix without invoking any engine."""

import argparse
import csv
from collections import Counter
import gzip
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import challenges
from truth import (HERE, MATRIX, SUITE, SLICES, answer, digest, file_hash, generate, need,
                   parse, score, solve, validate, wire, witness_bytes)

PACKETS = {
    "small": "649cfbb981df0be69ce72e730080c4b1af3649e2ccb0de6c8c2197a6d369a897",
    "expanded": "2c27e361bc985909332b6e55e9e3b4be74eee2277809e801bd4dfc618aa99a70",
    "control": "546cb84129216a9155a724a90d01e31c786cb00228d82910a3cb5490bd35386f",
}
MATCH = dict(small="small", expanded="expanded", control32="control", pressure32="control")
ARMS = "SUITVK"
BASE = (0, 1, 5, 2, 4, 3)
ORDER = tuple("".join(ARMS[(i+r) % len(ARMS)] for i in row)
              for r in range(len(ARMS)) for row in (BASE, BASE[::-1]))
PROFILES = ("small", "expanded", "control32", "pressure32", "control40", "pressure40",
            "boundary64", "boundary2", "boundary1", "guard1")


def compressed(path, limit=16 << 20):
    need(path.is_file() and not path.is_symlink(), 'regular gzip packet')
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


PINS = {"profiles.tsv": MATRIX, "suite.py": SUITE,
        "adversary.tsv": "a95fc955a7c4f371c48e0ec28ad82afb9923c3383a38c727455c73f0fdc561af",
        "adversary.py": "abdf94d66c360127298288fac989c40589b7dc34a7828f3749fd1b3610fefd2e"}


TEMPLATE = "6bbc10020ef267b5d837ff653abd80e34a09e8b251698a62438a826ea5259a0c"


def verify_kit(kit, registered, directory=None):
    """The controller seals the two source manifests only when the build is final."""
    template = (HERE/"producer-template.sha256").read_bytes()
    need(digest(template) == TEMPLATE, "producer template")
    baseline = {name: h for h, name in (line.split("  ") for line in template.decode("ascii").splitlines())}
    need(kit.keys() == baseline.keys(), "producer file inventory")
    changes = {key for key in kit if kit[key] != baseline[key]}
    need(changes == {"PATCH.sha256", "SOURCE.sha256"}, "unbound or altered producer")
    need(all(re.fullmatch("[0-9a-f]{64}", h) for h in kit.values()), "source commitment")
    raw = "".join(f"{h}  {key}\n" for key, h in sorted(kit.items())).encode("ascii")
    need(digest(raw) == registered, "kit commitment")
    if directory is not None:
        need((directory/"SHA256SUMS").read_bytes() == raw, "kit manifest")
        need(all(file_hash(directory/key) == h for key,h in kit.items()), "kit file digest")
        need(re.fullmatch(rb"[0-9a-f]{64}  treatment\.diff\n", (directory/"PATCH.sha256").read_bytes()),
             "patch binding")
        source = (directory/"SOURCE.sha256").read_text("ascii").splitlines()
        need(any(line.endswith("/sparse.rs") for line in source), "sparse inverse source")
    return {k: kit[k] for k in sorted(changes)}


def roster(adversary):
    return ("adversary",) if adversary else PROFILES


def profiles(adversary=False):
    path = HERE/("adversary.tsv" if adversary else "profiles.tsv")
    need(file_hash(path) == PINS[path.name], "matrix changed")
    with path.open() as src:
        rows = list(csv.DictReader(src, delimiter="\t"))
    need(tuple(p["name"] for p in rows) == roster(adversary), "profile order")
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
    for block in range(1 + len(ORDER) * profile["cycles"]):
        if block:
            arms = ORDER[block-1]
            salt = f"union-return-342-v1:{(block-1)//2}:"
            keys = sorted(selected, key=lambda k: digest((salt+k).encode()), reverse=block % 2 == 0)
        else:
            arms, keys = "SUITVK", sorted(cases)
        for api in (("ids", "http") if block % 2 else ("http", "ids")):
            for arm in (arms if api == "ids" else arms[::-1]):
                jobs.append(dict(name=f"{len(jobs)+1:03d}", block=block, api=api, arm=arm, order=keys))
    count = sum(len(j["order"]) * (2 if j["block"] else 1) for j in jobs)
    need(count == profile["assigned"], "unexpected assignment")
    for api in ("ids", "http"):
        rows = ["".join(j["arm"] for j in jobs if (j["api"], j["block"]) == (api, k))
                for k in range(1, 1 + len(ORDER)*profile["cycles"])]
        if rows:
            need(all(sorted(row) == sorted(ARMS) for row in rows), "arm permutations")
            need(all(Counter(col) == Counter(ARMS * 2) for col in zip(*rows, strict=True)), "positions")
            adj = Counter(pair for row in rows for pair in zip(row, row[1:]))
            need(len(adj) == 30 and set(adj.values()) == {2}, "adjacent carryover")
    return jobs


def check_plan(plan, profile, jobs):
    config = {k: profile[k] for k in ("cycles", "memory_mib", "scale", "pressure", "boundary_depth")}
    config.update(timeout=10, cache_mib=32, threads=1)
    need(plan["version"] == "union-return-361-v1" and all(plan["kit"][k]==v for k,v in PINS.items()), "wrong registration version")
    need(wire(config) == wire(plan["config"]) and wire(jobs) == wire(plan["schedule"]), "job or profile drift")
    need(plan["graph"] == profile["graph_sha256"] and plan["cases"] == profile["cases_sha256"]
         and plan["triples"] == profile["triples"] and plan["assigned"] == profile["assigned"]
         and plan["rows"] == 100000 and plan["bytes"] == 32 << 20, "plan dimensions")


def registration_index(path, pin, adversary=False):
    if path is None:
        need(pin is None, "index path required")
        return None
    registered = one(path)
    need(pin == digest(wire(registered)), "registration index pin")
    need(set(registered) == {"profiles", "kit", "assigned", "binaries"}
         and registered["assigned"] == (60 if adversary else 8760) and type(registered["assigned"]) is int,
         "matrix enrollment")
    need(re.fullmatch(r"[a-f0-9]{64}", registered["kit"]), "kit digest")
    binaries = registered["binaries"]
    need(set(binaries) == {"stock", "patch"}, "binary roster")
    for pair in binaries.values():
        need(set(pair) == {"ids", "http"}, "API roster")
        for desc in pair.values():
            need(set(desc) == {"path", "sha"} and type(desc["path"]) is str and desc["path"]
                 and re.fullmatch(r"[a-f0-9]{64}", desc["sha"]), "binary descriptor")
    need(len({app["sha"] for pair in binaries.values() for app in pair.values()}) == 4, "aliased executable")
    plans = {}
    for name, row in zip(roster(adversary), registered["profiles"], strict=True):
        need(set(row) == {"name", "pin"} and row["name"] == name
             and re.fullmatch(r"[a-f0-9]{64}", row["pin"]), "profile pin")
        plans[name] = row["pin"]
    need(len(set(plans.values())) == len(roster(adversary)), "duplicate profile plan")
    return dict(plans=plans, kit=registered["kit"], binaries=binaries)


def panels(registration=None, index=None, adversary=False, bound_kit=None):
    need(registration is None or index is not None, "trusted index required with registration")
    need(bound_kit is None or registration is not None, "bound kit requires registration")
    checked = {}
    for profile in profiles(adversary):
        name = profile["name"]
        plan = data = cases = None
        if registration is not None:
            root = registration/name
            pin = (root/"pin").read_bytes()
            plan = one(root/"plan/plan.json")
            need(pin == (digest(wire(plan))+"\n").encode(), "plan pin")
            need(index["plans"][name] == digest(wire(plan)), "wrong enrolled plan")
            verify_kit(plan["kit"], index["kit"], bound_kit)
            need(wire(plan["binaries"]) == wire(index["binaries"]), "binary mismatch")
            data = (root/"plan/graph.nt").read_bytes()
            cases = one(root/"plan/cases.json")
        if adversary:
            cases, expected, orders, witnesses = challenges.authenticate(profile, data, cases)
        else:
            key = (profile["graph_sha256"], profile["cases_sha256"])
            if data is not None:
                validate(profile, data, cases)
            elif key not in checked:
                data, cases = generate(profile)
            if key not in checked:
                outputs = solve(data, cases, profile["pressure"], profile["boundary_depth"])
                checked[key] = cases, *outputs
            cases, expected, orders, witnesses = checked[key]
        data = None
        ref = MATCH.get(name)
        references = jena(ref, profile, cases, expected, orders) if ref else {}
        jobs = schedule(profile, cases)
        if plan:
            check_plan(plan, profile, jobs)
        yield profile, cases, expected, orders, witnesses, references, jobs, plan


def preflight(registration=None, index=None, adversary=False, bound_kit=None):
    graphs = {}
    rows = []
    for p, cases, expected, orders, witnesses, refs, jobs, plan in panels(registration,index,adversary,bound_kit):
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
    shape = len(graphs),sum(p["jobs"] for p in rows),sum(p["assigned"] for p in rows)
    need(shape == ((1,12,60) if adversary else (6,408,8760)), "matrix coverage")
    for depth in (() if adversary else (2, 256, 8194)):
        need(compressed(HERE/"paths"/f"depth-{depth}.tsv.gz") == witness_bytes(depth), "path certificate")
    result = dict(profiles=rows, graphs=graphs, version="union-return-361-v1")
    if registration is not None:
        result["bindings"] = verify_kit(plan["kit"], index["kit"])
        result["kit"] = index["kit"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adversary", action="store_true")
    parser.add_argument("--bounds", action="store_true", help="only symbolic capacities, generate no graph")
    parser.add_argument("--registration", type=Path)
    parser.add_argument("--bound-kit", type=Path)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--index-sha256")
    args = parser.parse_args()
    if args.bounds:
        need(not (args.registration or args.index or args.index_sha256 or args.adversary or args.bound_kit), "bounds only")
        sys.stdout.buffer.write(wire(challenges.budget()))
        return
    need(bool(args.registration) == bool(args.index), "registration and index go together")
    index = registration_index(args.index, args.index_sha256,args.adversary)
    sys.stdout.buffer.write(wire(preflight(args.registration,index,args.adversary,args.bound_kit)))


if __name__ == "__main__":
    main()
