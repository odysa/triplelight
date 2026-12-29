"""Verify the archived packets, join answer receipts and reconcile the overview."""

import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
import lzma
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEALS = {
    "original": "509f07f2e359e76bb5c7a9b13d8e3d0eea78e4e9bae4c19ca95175f563e378bf",
    "jena": "11c8d03494618d4e1f9519ad63d8bb7c74b5ac2c02e51a3698d3159361f7fa17",
    "adaptive": "673b69e2c8519b95b37e70735940550f53453f982ce4e0b92807f8b86407c311",
    "span": "a03389a64d64e1697b7602f097c4ae69f04144cfaa7a8469b1d375afab40740e",
    "route": "19c986c9e0a43f6187bdcbd9183002fd8129c96a613a324edda26b56685c12cc",
}
SOURCES = "cdfa1e2f9fe9d2ba18aca478273dd8faeb373beec523e418e6dac0d92eebedb6"
INTEGRATION = "24bd4cf73e1b5c7e07c47ac4036c94c3205d19269039c231e9c1ef3d18fe8740"


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pinned(path, expected):
    data = path.read_bytes()
    need(digest(data) == expected, f"wrong digest for {path.name}")
    return data


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as out:
        out.write(data)


def manifest(raw):
    pins = {}
    for line in raw.decode().splitlines():
        h, name = line.split("  ", 1)
        p = Path(name)
        need(p.parts and name == p.as_posix() and not p.is_absolute() and
             ".." not in p.parts and name not in pins, "manifest path")
        pins[name] = h
    return pins


def stage(root):
    # Only declared files enter the isolated replay.
    top = (HERE / "SHA256SUMS").read_bytes()
    pins = manifest(top)
    need(set(pins) == {"README.md", "series.py", "verify.sh"} |
         {n + "/SHA256SUMS" for n in SEALS}, "wrapper inventory")
    for label, seal in SEALS.items():
        name = label + "/SHA256SUMS"
        need(pins[name] == seal, "changed input seal")
        pins.update({label + "/" + p: h for p, h in manifest(pinned(HERE / name, seal)).items()})
    for path, h in pins.items():
        put(root / "series" / path, pinned(HERE / path, h))
    put(root / "series/SHA256SUMS", top)
    source = HERE.parent / "path-union-source-01"
    raw = pinned(source / "SHA256SUMS", SOURCES)
    put(root / "source/SHA256SUMS", raw)
    for path, h in manifest(raw).items():
        put(root / "source" / path, pinned(source / path, h))
    snapshot = HERE.parent / "path-union-wd-01/integration.json.xz"
    reader = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 << 20)
    files = json.loads(reader.decompress(pinned(snapshot, INTEGRATION), 1 << 20))
    expected = manifest((root / "source/final.sha256").read_bytes())
    need(reader.eof and not reader.unused_data and files.keys() == expected.keys(), "source snapshot")
    for path, h in expected.items():
        data = files[path].encode()
        need(digest(data) == h, "source file")
        put(root / "final" / path, data)


def read_gzip(path):
    with gzip.open(path, "rb") as stream:
        return json.load(stream)


def wire(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def join_profile(files, profile, tape):
    """Rebuild Jena's native answer ledger directly from the original sessions."""
    reg = f"registration/{profile}/"
    plan = json.loads(files[reg + "plan/plan.json"])
    need(tape["plan"] == files[reg + "pin"].strip() and tape["conf"] == plan["config"]
         and tape["schedule"] == digest(wire(plan["schedule"])), "plan or schedule")
    for field, file in (("cases", "cases.json"), ("graph", "graph.nt")):
        # The pressure and high-budget controls reference the same stored graph.
        entry = reg + "plan/" + file
        if entry == "registration/pressure/plan/graph.nt":
            entry = "registration/control/plan/graph.nt"
        need(tape[field] == digest(files[entry].encode()), "graph or query set")
    seals, rows = [], []
    for job in plan["schedule"]:
        label = job["name"]
        prefix = f"trial/{profile}/run/{label}/"
        receipt = json.loads(files[prefix + "receipt.json"])
        samples = files[prefix + "samples.jsonl"]
        seals.append([label, digest(samples.encode()), receipt["log_sha"]])
        for line in samples.splitlines():
            obs = json.loads(line)
            rec = obs["record"]
            rows.append([label, obs["phase"], obs["case"], rec["status"], obs["body"],
                         rec.get("id_rows"), rec.get("http_status")])
    need(wire(seals) == wire(tape["seals"]) and wire(rows) == wire(tape["rows"]),
         "worker receipt or answer identity")
    return Counter(r[3] for r in rows)


def answers():
    jena = HERE / "jena"
    summaries = json.loads((jena / "summary.json").read_bytes())
    for panel, summary in zip(("pilot", "strict"), summaries, strict=True):
        packet = HERE / "original/captures" / panel / "observations.json.gz"
        raw = read_gzip(packet)["files"]
        root = jena / "evidence" / summary["registration"]
        counts = Counter()
        for profile in ("small", "expanded", "control", "pressure"):
            tape = read_gzip(root / (profile + ".answers.json.gz"))
            counts.update(join_profile(raw, profile, tape))
        need(counts == {"ok": 4926, "memory_limit": 18}, panel + " outcomes")
        totals = summary["native"]
        need((totals["jena_direct"], totals["slice_legal"]) == (4862, 64), "Jena comparison")
    need(summaries[0]["jena_mode"] == "legacy" and summaries[1]["jena_mode"] == "strict", "Jena mode")


def table(study, name):
    with (HERE / study / (name + ".tsv")).open(newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def one(rows, **filters):
    match, = (r for r in rows if all(r[k] == v for k, v in filters.items()))
    return match


def inputs():
    """Follow graph and case identities across changing schedules and arm sets."""
    strict = HERE / "jena/evidence/02"
    plans = json.loads((strict / "plans.json").read_bytes())["profiles"]
    shared = None
    for study in ("adaptive", "span", "route"):
        kit = "synthetic" if study == "route" else "synthetic01"
        rows = table(study + "/evidence/" + kit, "profiles")
        profiles = {r["name"]: {k: v for k, v in r.items() if k not in ("cycles", "assigned")}
                    for r in rows}
        need(len(profiles) == len(rows) == 10 and (shared is None or profiles == shared),
             "ten common profiles")
        shared = profiles
        for name, plan in plans.items():
            trial = profiles[name + "32" if name in ("control", "pressure") else name]
            need(plan["cases"] == trial["cases_sha256"] and plan["graph"] == trial["graph_sha256"]
                 and int(trial["memory_mib"]) == plan["conf"]["memory_mib"], "strict fixture reuse")
            # The later kits use one ARQ control receipt for the identical graph/cases at both budgets.
            ref = plans["control"] if name == "pressure" else plan
            need(all(plan[k] == ref[k] for k in ("cases", "graph")), "shared ARQ inputs")
            arq = ref["reference"] + ".json.gz"
            baseline = (strict / arq).read_bytes()
            need((HERE / study / "evidence/independent/arq" / arq).read_bytes() == baseline, "ARQ reuse")


def coverage():
    for study, attempted, refused in (("adaptive", 8760, 176), ("span", 17892, 176), ("route", 11160, 72)):
        rows = table(study, "coverage")
        total = [sum(int(r[k]) for r in rows) for k in ("assigned", "matches", "refusals")]
        need(total == [attempted, attempted - refused, refused], study + " coverage")
    challenge = table("adaptive", "pressure")
    for api in ("http", "ids"):
        for arm, matches in (("C", 0), ("A", 3)):
            calls = [r for r in challenge if (r["api"], r["arm"], r["profile"]) == (api, arm, "pressure40")]
            need(len(calls) == 3 and sum(r["outcome"] == "match" for r in calls) == matches,
                 "40K diagnostic")
        for panel, outcome in (("boundary1", "match"), ("guard1", "refusal")):
            row = one(challenge, profile=panel, case="boundary_deep16", arm="A", api=api)
            need(row["candidates_seen"] == "65535" and row["outcome"] == outcome, "depth sensitivity")


def comparisons():
    for api, rounded in (("ids", "7.351"), ("http", "2.742")):
        row = one(table("original", "summary"), campaign="strict", profile="expanded",
                  api=api, **{"pass": "first"})
        need(format(float(row["SP"]), ".3f") == rounded, "strict stock / packed")
    by_case = {(r["profile"], r["api"], r["case"]): r for r in table("span", "footprint")}
    smaller = []
    for r in table("span", "labels"):
        if r["clock"] != r["api"] + "_ns":
            continue
        f = by_case[r["profile"], r["api"], r["case"]]
        if int(f["T_search"]) < int(f["I_search"]):
            smaller.append(r)
    need(len({(r["profile"], r["case"]) for r in smaller}) == 12 and len(smaller) == 48 and
         sum(float(r["IT"]) < 1 for r in smaller) == 36, "smaller arrays and slower calls")
    repeat = [r for r in table("span", "blocks") if (r["profile"], r["clock"], r["pass"]) ==
              ("expanded", "ids_ns", "repeat")]
    need(len(repeat) == 18 and all(int(r["I_ns"]) < int(r["T_ns"]) for r in repeat), "span losses")
    r = one(table("span", "overview"), profile="expanded", api="ids", **{"pass": "repeat"})
    need(round(float(r["ST"]), 3) == 7.998 and round(float(r["IT"]), 3) == 0.775,
         "span controls")
    for api in ("http", "ids"):
        row = one(table("route", "mechanism"), profile="expanded", api=api)
        need((row["T_total"], row["R_total"]) == ("26545", "25040"), "routing seeks")
        for case in ("overlap", "overlap_swapped"):
            probe = one(table("route", "probes"), profile="adversary", api=api, case=case)
            need(int(probe["V_minus_R"]) == 257, "survey penalty")
    panels = [r for r in table("route", "overview") if r["profile"] in ("small", "expanded")]
    need(len(panels) == 8 and max(float(r["TR"]) for r in panels) == 0.99989057, "routing losses")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--stage", type=Path)
    action.add_argument("--audit", action="store_true")
    args = cli.parse_args()
    if args.stage:
        stage(args.stage)
    else:
        answers()
        inputs()
        coverage()
        comparisons()
        print("Joined both Jena ledgers to 9,888 timed and diagnostic calls. Checked all four studies.")
