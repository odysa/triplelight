"""Verify the original campaign commitments, then score all matched repetitions."""

import argparse
import gzip
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from summarize import report, show

HERE = Path(__file__).resolve().parent
PIN = "edf1fb64fc968b89945c495f0030cd409ab05bf0"
SEALS = {
    "guard": "0f3d2077a93174e26e0c9edf4d300afa7c0e174d5ac8fa28fcd6db6509a77608",
    "stream": "a2f88d97f9ab0fd60b29d176ba2144dfaaccd41ee9d24ca15c6ed067935ef3b4",
}
# Block zero precedes the balanced orders. Digits index the original arm labels.
ARMS = {"guard": ("raw", "immediate", "guarded"), "stream": ("raw", "I", "G", "SI", "SG")}
ORDERS = {
    "guard": "012 012 210 120 021 201 102",
    "stream": "01234 01423 12034 23140 34201 40312 32410 43021 04132 10243 21304",
}
POLICY = {"raw": "raw", "I": "immediate", "SI": "immediate", "G": "guarded", "SG": "guarded"}
FLAGS = dict(TL_SUCCINCT_CUTS="span", TL_FIBER_GAP="bounded", TL_FIBER_WALK="both")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(data):
    return sha256(canonical(data)).hexdigest()


def load():
    def unpack(name, expected):
        data = gzip.decompress((HERE / name).read_bytes())
        require(sha256(data).hexdigest() == expected, name + " uncompressed digest")
        return data

    registry = unpack(
        "registry.json.gz", "87895166e390dae0da10d0e8bb4c9fd6eea0862e21cefc41142f947ee6ca118e"
    )
    records = unpack("calls.jsonl.gz", "96348d6a88df5b5fac5a75fc2268c83c9f4f4e9a3f19aebc1f892f8185e8990b")
    return json.loads(registry), [json.loads(line) for line in records.splitlines()]


def schedule(study, panels):
    for block, order in enumerate(ORDERS[study].split()):
        for label in sorted(panels, reverse=block % 2 == 0):
            for i in order:
                yield [block, label, ARMS[study][int(i)]]


def projection(arm):
    return "Raw" if arm == "raw" else "Stream" if arm in ("SI", "SG") else "Marks"


def request(packet, arm):
    """Reconstruct a registered request from an ordered positive-product packet."""
    require(arm in POLICY and packet["outer"] == "left", "packet mode")
    q = {key: packet[key] for key in ("left", "right", "predicate")}
    q.update(
        projection=projection(arm),
        policy="Meeting",
        positions=True,
        retire=True,
        star=False,
        records=2**22,
        owner_keys=2**20,
        mask_words=2**19,
    )
    if POLICY[arm] == "guarded":
        q["guard"] = "selected"
    return q


def check_plans(registry):
    g, s = (registry[key]["plan"] for key in SEALS)
    a, b = (registry[key]["start"] for key in SEALS)
    require(g["pin"] == PIN and not g["blocked"] and g["flags"] == s["flags"] == FLAGS, "settings")
    require(g["worker_sha"] == a["binary"] == s["worker"] == b["worker"], "worker identity")
    require(
        g["platform"] == a["platform"] == s["abi"] and g["timeout_s"] == s["timeout_s"] == 420,
        "platform or timeout",
    )
    require(digest(g) == a["plan_sha"] == s["control"] and digest(s) == b["plan"], "plan digest")
    require(a["worker_env"] == dict(FLAGS, LC_ALL="C", RAYON_NUM_THREADS="1"), "environment")
    panels = g["plan"]
    require(
        Counter(p["family"] for p in panels.values()) == dict(ordinary=26, supplemental=20, alias=5, hub=4),
        "panel coverage",
    )
    require(len({p["image"] for p in panels.values()}) == 39, "image count")
    for study, plan in zip(SEALS, (g, s)):
        require(plan["slots"] == list(schedule(study, panels)), study + " schedule")
    for label, p in panels.items():
        prices = p["expected"]
        for arm, key in zip(("raw", "I", "G"), ARMS["guard"]):
            require(p["arms"][key] == s["queries"][f"{label}.{arm}.json"], label + " shared request")
        require(
            len({v["mass"] for v in prices.values()}) == 1
            and all(v["forward"] == v["reverse"] and v["diagonal"] == 0 for v in prices.values()),
            label + " oracle",
        )
        require(prices["guarded"]["forward"] <= prices["raw"]["forward"], label + " bound")
        if p["family"] in ("alias", "hub"):
            k = int(label.rsplit("-", 1)[1])
            alias = p["family"] == "alias"
            rounds = (k + 2, 2 * k + 1, k + 2) if alias else (2 * k - 1, 1, 1)
            require(
                tuple(prices[key]["forward"] for key in ARMS["guard"]) == rounds
                and prices["raw"]["mass"] == (4 if alias else k * k),
                label + " control",
            )
    return panels


def check_worker(body, panel, arm, wall, where):
    policy = POLICY.get(arm, arm)
    guarded = policy == "guarded"
    price = panel["expected"][policy]
    search, prep = body["search"], body["prepare"]
    require(
        body["arm"] == panel["partition"] + "-fibers"
        and body["schema"] == "fiber-reach-v2"
        and body["policy"] == "Meeting"
        and body["positions"]
        and body["retire"]
        and not body["defer"]
        and body["projection"] == projection(arm)
        and not {"failure", "support", "reuse"} & body.keys()
        and body.get("guard") == ("selected" if guarded else None),
        where + " configuration",
    )
    require(
        body["mass"] == str(price["mass"])
        and search["diagonal"] == "0"
        and search["rounds"] == price["forward"]
        and search["events"] == [price["forward"], price["reverse"]]
        and search["starts"] == [price["f_starts"], price["r_starts"]]
        and all(search[k] == price[k] for k in ("ends", "pairs", "meetings", "reuse")),
        where + " oracle",
    )
    require(("selection" in body) == guarded, where + " selection mode")
    if guarded:
        sel = body["selection"]
        require(
            not sel["fallback"]
            and all(sel[k] == price[k] for k in ("left", "right", "cells", "collisions")),
            where + " selected cells",
        )
    if arm in ("SI", "SG"):
        require(prep["mask_bytes"] == prep["work"]["read_bytes"] == 0, where + " stream preparation")
    clocks = (body["ns"], prep["ns"], body["open_ns"])
    require(
        all(type(x) is int and x >= 0 for x in clocks) and 0 < body["ns"] <= sum(clocks) <= wall,
        where + " clock",
    )
    require(search["peak_records"] <= 2**22, where + " records")


def receipt(study, entry, rows, panels):
    """Restore the original hashed inventory, including the empty stderr of every successful call."""
    start = digest(entry["start"])
    stream = study == "stream"
    manifest = {"start.json": start} if stream else {}
    meta = "measurement.json" if stream else "attempt.json"
    for i, (row, (block, label, arm)) in enumerate(zip(rows, entry["plan"]["slots"], strict=True)):
        where = f"{study}/{i:04d}"
        process, body = row["process"], row["worker"]
        require(
            row["campaign"] == study
            and row["calibration"] is (block == 0)
            and (process["slot"], process["block"], process["panel"], process["arm"])
            == (i, block, label, arm),
            where + " assignment",
        )
        require(process["status"] == "ok" and process["exit_code"] == 0, where + " process")
        check_worker(body, panels[label], arm, process["wall_ns"], where)
        manifest[f"{i:04d}/{meta}"] = digest(process)
        manifest[f"{i:04d}/stdout"] = digest(body)
        manifest[f"{i:04d}/stderr"] = sha256(b"").hexdigest()
    index = manifest if stream else dict(files=manifest, start=start, processes={"ok": len(rows)})
    require(digest(index) == SEALS[study], study + " capture seal")


def verify(registry, rows):
    panels = check_plans(registry)
    offset = 0
    for study in SEALS:
        end = offset + len(registry[study]["plan"]["slots"])
        receipt(study, registry[study], rows[offset:end], panels)
        offset = end
    require(offset == len(rows) == 4180, "call inventory")
    return panels


def cross_check(source, registry, panels):
    """Optionally rejoin the 46 pre-existing oracle records at the published source pin."""
    root = source / "bench/results/role-prefix-panels"

    def ledger(name, pin):
        data = (root / name).read_bytes()
        require(sha256(data).hexdigest() == pin, name + " digest")
        return json.loads(data)

    guards = ledger("guard.json", "77aec3c33a7c16a4355c7d058d3fec0a7c22f053b9d2aa0a0a2e8b42e7863c37")
    old = ledger("retirement.json", "76014fec0550d1b8b0eba6e46e696b5492afc50cefe49ce08af36633f4fd232f")
    keys = {("Raw", "0"): "raw", ("Marks", "0"): "immediate", ("Marks", "1"): "guarded"}
    for label, lines in (guards["panels"] | guards["extras"]).items():
        p = panels[label]
        values = {}
        for line in lines:
            proj, policy, star, guarded, *nums = line.split()
            if (policy, star) == ("Meeting", "0") and (proj, guarded) in keys:
                values[keys[proj, guarded]] = dict(zip(guards["fields"], map(int, nums), strict=True))
        require(values == p["expected"], label + " historical oracle")
        if label in guards["extras"]:
            z = root / "guard-images" / (label + ".gz")
            require(sha256(gzip.decompress(z.read_bytes())).hexdigest() == p["image"], label + " fixture")
            continue
        pins = old["campaigns"]["retire/" + label]["pins"]
        tag = label.split("-", 1)[1]
        path = (
            source / "bench/results/role-prefix-yago/registry" / (tag + ".json")
            if "-" in tag
            else source / "bench/vldb/unified/radical/results/spans/registry" / (p["snapshot"] + ".json")
        )
        data = path.read_bytes()
        require(
            sha256(data).hexdigest() == pins["packet"]["sha256"] and p["image"] == pins["image"]["sha256"],
            label + " registered image or packet",
        )
        packet = json.loads(data)
        require(digest(packet) == p["query"], label + " packet")
        for arm in POLICY:
            expected = registry["stream"]["plan"]["queries"][f"{label}.{arm}.json"]
            require(digest(request(packet, arm)) == expected, label + " request " + arm)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="optional checkout of " + PIN)
    cli.add_argument("--json", action="store_true", help="print all block measurements and ratios")
    args = cli.parse_args()
    registry, rows = load()
    panels = verify(registry, rows)
    if args.source:
        cross_check(args.source, registry, panels)
    results = report(rows, panels)
    if args.json:
        print(json.dumps(results, sort_keys=True, separators=(",", ":"), allow_nan=False))
    else:
        show(results)


if __name__ == "__main__":
    main()
