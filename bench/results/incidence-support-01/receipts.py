"""Rebuild original wire, resource and rejection receipts from compact, public fields."""
import json
from metadata import (KIT, MODES, PINS, READERS, REF, REJECTS, ROOT, STEP, checked,
                      digest, labels, line, manifest, marginal, match, need, packed, sha)

PUBLIC = {"mini":"9846fb239787dddc5efdd0cdbf3e1550d18e5bdbf291118e487409ce90485209",
          "real":"cbe13d8ee57c0326ddcae5372d31cbd8d2cf27dba0c2d8cbabc021125dcb77bc"}
COSTS = ("user_us","system_us","major_faults","minor_faults","rss_peak_bytes")


def load():
    root = ROOT/"evidence"
    prior = json.loads(checked(root/"reference.json",REF))
    data,pins = {},{}
    for stage in PINS:
        data[stage] = json.loads(checked(root/(stage+".json"),PUBLIC[stage]))
        pins[stage] = manifest(checked(root/(stage+".sha256"),PINS[stage]),stage)
    return data,pins,prior


def attest(obj,pins,key):
    match(packed(obj),pins[key],key)


def registration(stage, data, pins, prior):
    reg = data["registration"]
    attest(reg,pins,"registration.json")
    need(reg["schema"] == "supportstudy1180-v1" and reg["stage"] == stage
         and reg["kit"] == KIT and reg["order"] == list(MODES) and reg["prefix_bytes"] == STEP
         and reg["sources"]["historical"] == REF, "study binding")
    need(set(reg["binaries"]) == set(READERS) and all(map(sha,reg["binaries"].values())),
         "binary pins")
    if stage == "mini":
        need(reg["deadline_s"] == 120 and reg["prior"] is None
             and reg["inputs"] == pins["expected.json"],"mini registration")
        attest(data["expected"],pins,"expected.json")
        return
    seg = prior["seg"]
    need(reg["deadline_s"] == 7200 and reg["prior"] == PINS["mini"]
         and reg["inputs"]["seg"] == [seg["sha256"],seg["bytes"]]
         and reg["inputs"]["coarse"][1] == 4814939928, "real registration")
    need(set(prior["verified_orders"]) == {"OPS","OSP","POS","PSO","SOP","SPO"},
         "historical validation")
    for role in ("s","o"):
        r = data["roles"][role]
        ref = prior["roles"][role]
        need(r["predicates"] == prior["predicates"] and r["triples"] == prior["triples"]
             and all(r[k] == ref[k] for k in ("keys","pairs","shared_triples"))
             and r["pairs"]*16 == ref["bytes"],"historical population")


def worker(data,pins,name,stream,exit_code):
    event = data["workers"][name]
    need(set(event) == {"exit","child","supervisor","wall_ns"} and event["exit"] == exit_code
         and 0 < event["wall_ns"] <= data["registration"]["deadline_s"]*10**9, "worker outcome")
    for actor in ("child","supervisor"):
        costs = event[actor]
        need(set(costs) == set(COSTS) and all(type(v) is int and v >= 0 for v in costs.values())
             and costs["rss_peak_bytes"] > 0,"process charges")
    # Reusing the same stream record reconstructs two independently sealed receipts.
    attest(dict(event,stream=stream),pins,name+".receipt")


def stream_checks(stage,data,pins):
    s,o = (data["roles"][role] for role in ("s","o"))
    union = s["pairs"] + o["pairs"] - data["profiles"]["joint"]["cross"]["both_pairs"]
    summary = dict(roles=data["roles"],union=union)
    need(set(data["streams"]) == set(data["heaps"]) == set(MODES),"stream inventory")
    p = s["predicates"]
    heaps = {}
    for mode in MODES:
        count = data["roles"][mode]["pairs"] if mode != "dual" else union
        wire = data["streams"][mode]
        need(set(wire) == {"sha256","prefixes","bytes"} and wire["bytes"] == labels(mode)*count
             and sha(wire["sha256"]) and len(wire["prefixes"]) == wire["bytes"]//STEP
             and all(map(sha,wire["prefixes"])) and STEP % labels(mode) == 0, "record framing")
        for reader in READERS:
            worker(data,pins,reader+"-"+mode,wire,0)
        text = marginal(summary,mode)
        heap = data["heaps"][mode]
        heads,leaves,b,sreads,oreads,ereads = heap
        heaps[mode] = b
        need(heads == leaves == p and sreads == (0 if mode=="o" else s["triples"])
             and oreads == ereads == (0 if mode=="s" else o["pairs"]), "SEG axis visits")
        match((text+line("heap",*heap)).encode("ascii"),pins["seg-"+mode+".stderr"],"SEG marginals")
        if stage == "mini":
            oracle = data["expected"]
            need(text == oracle["common"][mode] and s["predicates"] == oracle["predicates"]
                 and s["triples"] == oracle["triples"]
                 and wire["sha256"] == pins[mode+".bin"] == oracle["sha256"][mode+".bin"],
                 "fixture oracle")
    # Observed fixed allocator cost for this binary, including its 256 KiB writer.
    shared = heaps["s"]+heaps["o"]-heaps["dual"]
    need(shared == 262144 + p*1432 and shared <= min(heaps["s"],heaps["o"]),
         "per-predicate heap reconciliation")


def faults(data,pins):
    expected = data["expected"]["faults"]
    need(set(expected) == {f"{kind}.{reader}" for kind in REJECTS for reader in READERS},
         "corrupt fixture coverage")
    blank = dict(bytes=0,prefixes=[],sha256=digest(b""))
    for label,fault in expected.items():
        name = "reject-"+label
        need(fault["mode"] == "dual" and label.endswith("."+fault["worker"]),"mutation target")
        worker(data,pins,name,blank,1)
        match(('Error: "'+fault["reason"]+'"\n').encode("ascii"),pins[name+".stderr"],"reason")


def audit(data,indices,prior):
    for stage in ("mini","real"):
        d,pins = data[stage],indices[stage]
        names = {reader+"-"+mode for reader in READERS for mode in MODES}
        if stage == "mini":
            names.update("reject-"+k for k in d["expected"]["faults"])
        need(set(d["workers"]) == names, "all worker charges")
        registration(stage,d,pins,prior)
        stream_checks(stage,d,pins)
    faults(data["mini"],indices["mini"])
    for key in ("sources","binaries","kit","prefix_bytes"):
        need(data["real"]["registration"][key] == data["mini"]["registration"][key],
             "preceding fixture and real binding")
