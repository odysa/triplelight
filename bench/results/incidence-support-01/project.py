"""Optional projection from sealed aggregate receipts. No wire, graph or launch file is read."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from metadata import (COLUMNS, MODES, PINS, READERS, REF, ROOT, VARIANTS, checked, digest, line,
                      manifest, marginal, match, need, original_summary, packed, roles)


def coarse_report(summary, mode):
    """Reconstruct the worker's exact table before suppressing tag extrema."""
    text = marginal(summary,mode)
    profiles = summary["profiles"]
    for role in roles(mode):
        data = profiles[role]
        for h in data["fan"]:
            text += line("fan",role,h["k"],h["keys"],h["triples"])
        for t in data["tags"]:
            need(0 <= t["first"] <= t["last"] < 2**64 and
                 t["first"] >> 60 == t["last"] >> 60 == t["tag"] and
                 t["last"]-t["first"]+1 == t["keys"]+t["holes"], "tag span")
            text += line("tag",role,t["tag"],t["keys"],t["first"],t["last"],t["holes"])
        usage = data["reuse"]
        text += line("reuse",role,*(usage[k] for k in ("adjacent","hits","occupied","units")))
        for variant in VARIANTS:
            text += line("size",role,variant,*(data["size"][variant][k] for k in COLUMNS))
    if mode == "dual":
        joint = profiles["joint"]
        text += line("cross",*(joint["cross"][k] for k in ("both_keys","both_pairs","equal_lists")))
        for variant in ("separate","edit"):
            text += line("size","dual",variant,*(joint["size"][variant][k] for k in COLUMNS))
    return text.encode("ascii")


def redact(profiles):
    result = {"joint":profiles["joint"]}
    for role in ("s","o"):
        body = profiles[role]
        result[role] = dict(
            fan=[[r["k"],r["keys"],r["triples"]] for r in body["fan"]],
            tags=[[r["tag"],r["keys"],r["holes"]] for r in body["tags"]],
            reuse=body["reuse"], size=body["size"])
    return result


def stage_files(folder,stage):
    seal = checked(folder/"EVIDENCE.sha256",PINS[stage])
    pins = manifest(seal,stage)

    def read(name):
        return checked(folder/name,pins[name])

    summary = json.loads(read("report.json"))
    registration = json.loads(read("registration.json"))
    streams, heaps = {}, {}
    for mode in MODES:
        for reader in READERS:
            worker = reader+"-"+mode
            info = json.loads(read(worker+".receipt"))
            stream = info.pop("stream")
            need(info == summary["worker_transactions"][worker], "resource record")
            if reader == "seg":
                streams[mode] = stream
                lines = read(worker+".stderr").decode("ascii").splitlines()
                heaps[mode] = list(map(int,lines[-1].split("\t")[1:]))
            else:
                need(streams[mode] == stream,"worker stream mismatch")
                match(coarse_report(summary,mode),pins[worker+".stderr"],"Coarse "+mode)
    public = dict(registration=registration, roles=summary["roles"], workers=summary["worker_transactions"],
                  streams=streams, heaps=heaps, profiles=redact(summary["profiles"]))
    if stage == "mini":
        public["expected"] = json.loads(read("expected.json"))
    raw = packed(original_summary(public,summary["profiles"]))
    match(raw,pins["report.json"],"original report")
    payload = packed(public)
    need(b'"first":' not in payload and b'"last":' not in payload and b'/' not in payload,
         "unsanitized metadata")
    return {stage+".sha256":seal, stage+".json":payload}


def projection(mini,real,reference):
    files = {"reference.json":checked(reference,REF)}
    for stage,folder in (("mini",mini),("real",real)):
        files.update(stage_files(folder,stage))
    return files


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mini",type=Path)
    cli.add_argument("real",type=Path)
    cli.add_argument("reference",type=Path)
    args = cli.parse_args()
    for name,raw in projection(args.mini,args.real,args.reference).items():
        need((ROOT/"evidence"/name).read_bytes() == raw, "projection "+name)
        print(digest(raw),name)


if __name__ == "__main__":
    main()
