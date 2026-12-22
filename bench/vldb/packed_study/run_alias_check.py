"""Check both physical endpoints and direct storage, metadata and pressure accounting."""
import argparse
from hashlib import sha256
from itertools import product
from pathlib import Path

import frame_transfer
from run_alias import OVERHEADS, panel
from run_alias_worker import CAPS, PROTOCOL
from run_calls_check import SOURCES as PRIOR, check as previous
from stream_certificate import require
from wd_cut_check import MEMORY, ROOT, SOURCES, load


CODE = {
    **{k: PRIOR[k] for k in ("frame_transfer.py", "sweep_keys.py", "sweep_strict.py")},
    "wd_cut_worker.py": SOURCES["wd_cut_worker.py"],
    "run_calls_check.py": "d6667922f59fe2bb8249af01e4c43c19450d7e01d534636580c6d0678fc3e370",
    "run_alias.py": "18074a4c03eb615b3dc2b3e5cc540ff2c6ae0bfc1f8cbf2d9caf362e94c63390",
    "run_alias_worker.py": "b1c7c373b3dc28568ddc1fa55d3542fd4d6e1610fe7b2b080e3b2a9533ee9ca1",
}
COMMITMENT = "f039c80c15894dfe28ba44fe6db3bf5d34644a451ccfd59423f4eec8013000cd"


def verify(base, row, group):
    safe = row["protect"]
    fee = row["fee"]
    plan = row["selection"]
    bill = row["bill"]
    n = bill["selected"]
    body = bill["stored_primary"]
    cheap, equal, expensive = bill["widths"]
    independent = group["counts"].get("free", 0)
    require(len(bytes.fromhex(row["mask"])) == 32 and 0 <= bill["mixed"] <= n
            and cheap+equal+expensive == n and min(bill["widths"]) >= 0
            and (not safe or not expensive), "unsafe selection")
    require(plan["saving"] == plan["standalone"]+plan["matched"] == base["stored"]-body-fee*n
            and 0 <= plan["unresolved"] <= plan["active"] <= group["keys"]
            and 0 <= plan["saving"] <= plan["upper"]
            and (plan["unresolved"] or plan["upper"] == plan["saving"]), "incorrect bound")
    require(bill["primary_bytes"][1] == body and 27*n <= base["stored"]-body <= 6171*n
            and n == bill["donor_calls"][1] <= bill["donor_calls"][0] <= n+255*bill["mixed"],
            "invalid repeated demand")
    if not plan["active"]:
        require(plan["matched"] == 0 and n <= independent and (safe or n == independent),
                "unexpected private choice")
    lo, hi = bill["delta_bytes"]
    require(lo <= hi and (not safe or hi <= 0), "wrong byte envelope")
    deltas = []
    for mode in range(2):
        requested = bill["primary_bytes"][mode]
        donors = bill["donor_calls"][mode]
        extra = bill["donor_bytes"][mode]
        require(bill["primary_calls"][mode]+donors == base["calls"][mode]
                and body <= requested <= base["bytes"][mode]
                and 27*donors <= extra <= 12342*donors, "unexpected call or transfer")
        deltas.append(requested+extra-base["bytes"][mode])
    require(all(lo <= d <= hi for d in deltas) and lo+hi == sum(deltas)
            and (not safe or deltas == [lo, hi]), "different endpoint deltas")


def validate_panel(doc, prior, references):
    require(doc["rows"] == prior["rows"] and doc["journal"] == prior["journal"]
            and doc["duplicate_directory_bytes"] == (doc["rows"]+255)//256*16, "source mismatch")
    for cap, group, old in zip(CAPS, doc["caps"], prior["caps"], strict=True):
        require(group["cap"] == cap == old["cap"] and group["keys"] == old["active"]
                and 2*group["prefix_bytes"] == old["prefix_bytes"]
                and sum(group["counts"].values()) == references, "changed coverage")
        by_mode = {}
        for (protect, fee), item in zip(product((False, True), OVERHEADS), group["results"], strict=True):
            require(item["protect"] is protect and item["fee"] == fee, "arm changed")
            verify(old["base"], item, group)
            bill = item["bill"]
            if fee:
                former = by_mode[protect, 0]
                if not former["selection"]["active"] and not item["selection"]["active"]:
                    require(former["mask"] == item["mask"] and former["bill"] == bill,
                            "free aliases changed")
            if protect:
                require(item["selection"]["saving"] <= by_mode[False, fee]["selection"]["upper"],
                        "safe arm exceeds call bound")
            by_mode[protect, fee] = item


def validate(doc):
    require(doc["sources"] == CODE and doc["protocol"] == PROTOCOL and doc["status"] == "checked",
            "unregistered alias worker")
    record = doc["resources"]
    require(0 < record["wall_ns"] <= 1200*10**9 and 0 < record["peak_rss"] <= MEMORY
            and record["user"] > 0 and record["system"] >= 0, "resource limit")
    previous()
    earlier = load(ROOT/"run-calls.json")
    fixed = load(ROOT/"cut.json")["fixed"]
    validate_panel(doc["main"], earlier["main"], fixed["unpriced"]["references"])
    control = doc["control"]
    path = ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz"
    words, _, _, journal = frame_transfer.load(path, control["rows"])
    validate_panel(control, earlier["control"], sum(bool(w >> 45 & 16383) for w in words))
    require(journal == control["journal"], "unrecognized public control")
    for new, old in zip(control["caps"], earlier["control"]["caps"], strict=True):
        require(new == panel(words, old["cap"], old["base"]), "public reconstruction")
    return {entry["cap"]: [row["selection"]["saving"] for row in entry["results"]]
            for entry in doc["main"]["caps"]}


def check(compare=None):
    path = ROOT/"run-alias.json"
    doc = load(path)
    require(sha256(path.read_bytes()).hexdigest() == COMMITMENT, "changed receipt")
    result = validate(doc)
    if compare:
        other = load(compare)
        require(validate(other) == result and other["main"] == doc["main"]
                and other["control"] == doc["control"], "different replay")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    print(check(parser.parse_args().compare))
