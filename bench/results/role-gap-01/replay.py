"""Verify and replay the traversal and reciprocal learning experiment from its recorded outputs."""

import argparse
import gzip
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from gap_stats import ARMS, DESIGN, DETAIL, diagnostics, score, show

HERE = Path(__file__).resolve().parent
REVISION = "f92bb503e57d415c4ddbbd2fefab7279374d3e10"
PLAN = "3127a09de5749c195ddc96a6fca856f783b21733aa611e4c1c45b4fc57dc9705"
CAPTURE = "69267e9a6a668e8aeeccc05843f07f5a8038800d9905276a662d26c85109812f"
CALLS = "f0b58ab80ab38d8c6eeaf784a92d6c8b3ec0f99a189dfbefea629a5cad85fc09"
SUMMARY = "11ec26dc5c9920c6b840b2fbb15750c24d146bdf09083ab069f93a082b23f4fe"
SOURCES = {
    "hybrid/reach/row/gaps.rs": "75a473c78b0baf33b19227c70f32132052f59b75a4076d4a62db786b4cc475c7",
    "trial/reach.rs": "92341c8ac19eb7ab9eb101afaf5938bf5eea2ef1d186bdc3e832e1830bc89e6b",
    "trial/resources.py": "6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6",
    "hybrid/reach/mod.rs": "eb4da1f3f0c29cb05ac8aef56ebee4b2392fcad7132253145771d5b42bf59387",
    "hybrid/reach/memo.rs": "cebd8a936837867d65251b0207f19415e70d9d861487430d8afbdf2b14929c76",
    "hybrid/reach/row.rs": "b855e92c53fe17e9ac054c3d5457eca783b71b379bbc81596d43bcf093d8aec1",
}
LIMIT = 131_072
# The first order is a separate calibration. The following ten balance arm position and carryover.
ORDERS = "01234 01423 12034 23140 34201 40312 32410 43021 04132 10243 21304".split()
PILOT = {
    part + "-" + name
    for part in ("role", "joint")
    for name in ("skew", "expanded-label", "compact-subClassOf", "citations")
}


def require(condition, problem):
    if not condition:
        raise ValueError(problem)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(value):
    return sha256(canonical(value)).hexdigest()


def check_source(root):
    for name, pin in SOURCES.items():
        path = root / "bench/vldb/unified" / name
        require(sha256(path.read_bytes()).hexdigest() == pin, name + " digest")


def load():
    def unpack(name, expected):
        data = gzip.decompress((HERE / name).read_bytes())
        require(sha256(data).hexdigest() == expected, name + " uncompressed digest")
        return data

    registry = unpack("registry.json.gz", "e97295704c056857674e38aa3ed310e5aeb19328d5a7f0451f4b3b106a513fb1")
    rows = unpack("calls.jsonl.gz", "6d8d452bed6d1171f15802325b8363763b4fea7041224cfc756ca545f0a86f27")
    pilot = unpack("pilot.jsonl.gz", "bd48e9b2c51398a8d7d93aa3314dc48af52e02874a38d84200fd121e0ab091e1")
    return (
        json.loads(registry),
        [json.loads(v) for v in rows.splitlines()],
        [json.loads(v) for v in pilot.splitlines()],
    )


def request(packet, arm):
    """Reconstruct a byte-identical worker request from the four registered input fields."""
    require(arm in ARMS and packet["outer"] == "left", "request mode")
    q = {k: packet[k] for k in ("predicate", "left", "right")}
    q.update(
        policy="Meeting",
        star=False,
        retire=True,
        positions=True,
        records=2**22,
        owner_keys=2**20,
        mask_words=2**19,
        projection=DESIGN[arm][0],
    )
    if arm != "raw":
        q["guard"] = "selected"
    if DESIGN[arm][1]:
        q["learn"] = ["reciprocal", LIMIT]
    return q


def check_plan(registry):
    plan, base, start = registry["plan"], registry["control"], registry["start"]
    require(digest(plan) == PLAN == start["plan"] and plan["source"] == REVISION, "plan digest")
    require(
        digest(base) == plan["control"] and base["worker_sha"] == plan["control_reader"],
        "historical oracle plan",
    )
    require(start["worker"] == plan["worker"] and start["script"] == plan["algorithm"], "worker or launcher")
    require(
        plan["flags"] == base["flags"] and plan["timeout_s"] == base["timeout_s"] == 420, "worker settings"
    )
    panels = base["plan"]
    require(
        not base["blocked"] and panels.keys() == registry["packets"].keys() == registry["sizes"].keys(),
        "input set",
    )
    require(
        Counter(v["family"] for v in panels.values()) == dict(ordinary=26, supplemental=20, alias=5, hub=4)
        and len({v["image"] for v in panels.values()}) == 39,
        "panel coverage",
    )
    queries = {}
    for name, p in panels.items():
        for arm in ARMS:
            queries[f"{name}.{arm}.json"] = digest(request(registry["packets"][name], arm))
        require(queries[name + ".raw.json"] == p["arms"]["raw"], name + " baseline")
    require(queries == plan["queries"], "request inventory")
    slots = [
        [b, n, ARMS[int(i)]]
        for b, order in enumerate(ORDERS)
        for n in sorted(panels, reverse=b % 2 == 0)
        for i in order
    ]
    require(slots == plan["slots"], "block schedule")
    return panels


def check_learning(body, arm, where):
    require(("learning" in body) == DESIGN[arm][1], where + " learning mode")
    if not DESIGN[arm][1]:
        return
    t, search = body["learning"], body["search"]
    require(t["requested"] == ["reciprocal", LIMIT], where + " request")
    flags = {"activated", "declined"}
    require(
        all(type(t[k]) is bool for k in flags)
        and all(type(t[k]) is int and t[k] >= 0 for k in set(DETAIL) - flags),
        where + " counters",
    )
    require(
        not (t["activated"] and t["declined"]) and (t["bytes"] > 0) == t["activated"] and t["bytes"] <= LIMIT,
        where + " capacity",
    )
    require(t["hits"] <= t["probes"], where + " probes")
    heads = sum(search["events"]) - search["ends"] + search["suppressed"]
    require(heads - search["alias_reads"] <= t["deliveries"] <= heads, where + " deliveries")
    require(
        t["activated"] or not any(t[k] for k in set(DETAIL) - flags - {"deliveries"}),
        where + " work without table",
    )
    require(t["unique"] == t["headers"] == t["header_bytes"] == 0, where + " singleton policy")


def check_gaps(body, arm, partition, where):
    enabled = DESIGN[arm][0] == "Gaps"
    require(("gaps" in body) == enabled, where + " traversal mode")
    if not enabled:
        return
    work, search = body["gaps"], body["search"]
    require(
        work.keys() == {"probes", "direct_heads", "skipped_aliases"}
        and all(type(x) is int and x >= 0 for x in work.values()),
        where + " gap counters",
    )
    if partition == "joint":
        require(
            not any((work["probes"], work["skipped_aliases"], search["alias_reads"], search["suppressed"])),
            where + " joint alias work",
        )
        require(work["direct_heads"] == sum(search["events"]) - search["ends"], where + " joint heads")
    else:
        require(not work["direct_heads"] and work["probes"] <= search["suppressed"], where + " role gap")


def check_contrasts(record, where):
    """Separate invariant search work from physical changes allowed by each factor."""
    sg, x, g, gx = (record[a] for a in ("SG", "X", "G", "GX"))
    physical = ("peak_records", "alias_reads", "suppressed")
    for body in (x, g, gx):
        for key in ("mass", "selection"):
            require(body[key] == sg[key], where + " policy " + key)
        for key, value in sg["search"].items():
            if key != "work" and key not in physical:
                require(body["search"][key] == value, where + " policy " + key)
    for a, b in ((sg, x), (g, gx)):
        require(
            a.get("gaps") == b.get("gaps") and all(a["search"][k] == b["search"][k] for k in physical),
            where + " learning changed traversal",
        )
    for a, b in ((sg, g), (x, gx)):
        require(all(a["search"][k] >= b["search"][k] for k in physical), where + " increased physical work")
    for key in ("activated", "declined", "bytes", "deliveries"):
        require(x["learning"][key] == gx["learning"][key], where + " activation " + key)


def check_worker(body, panel, arm, size, wall, where):
    raw = arm == "raw"
    expected = panel["expected"]["raw" if raw else "guarded"]
    prep, search = body["prepare"], body["search"]
    require(
        body["schema"] == "fiber-reach-v2"
        and body["arm"] == panel["partition"] + "-fibers"
        and body["policy"] == "Meeting"
        and body["positions"]
        and body["retire"]
        and not body["defer"]
        and body["projection"] == DESIGN[arm][0]
        and body["size"] == size
        and body.get("guard") == (None if raw else "selected")
        and not {"failure", "support", "reuse"} & body.keys(),
        where + " configuration",
    )
    require(
        body["mass"] == str(expected["mass"])
        and search["diagonal"] == "0"
        and search["rounds"] == expected["forward"]
        and search["events"] == [expected["forward"], expected["reverse"]]
        and search["starts"] == [expected["f_starts"], expected["r_starts"]]
        and all(search[k] == expected[k] for k in ("pairs", "ends", "meetings", "reuse")),
        where + " oracle",
    )
    require(("selection" in body) == (not raw), where + " selection")
    if not raw:
        sel = body["selection"]
        require(
            not sel["fallback"]
            and all(sel[k] == expected[k] for k in ("left", "right", "cells", "collisions")),
            where + " guarded product",
        )
        require(prep["mask_bytes"] == prep["work"]["read_bytes"] == 0, where + " stream preparation")
    clocks = (body["ns"], prep["ns"], body["open_ns"])
    require(
        all(type(x) is int and x >= 0 for x in clocks) and 0 < body["ns"] <= sum(clocks) <= wall,
        where + " clock",
    )
    require(search["peak_records"] <= 2**22, where + " record limit")
    check_learning(body, arm, where)
    check_gaps(body, arm, panel["partition"], where)


def check_rows(registry, rows, *, pilot=False):
    slots = registry["plan"]["slots"]
    indexes = (
        [i for i, (b, n, _) in enumerate(slots) if b == 0 and n in PILOT] if pilot else range(len(slots))
    )
    require(len(rows) == len(indexes), "call inventory")
    inventory = {"start.json": digest(registry["start"])}
    record = {}
    for row, slot in zip(rows, indexes, strict=True):
        block, name, arm = slots[slot]
        phase = "pilot" if pilot else "calibration" if block == 0 else "scored"
        p, body = row["process"], row["worker"]
        where = f"{phase}/{slot:04d}"
        require(
            row["phase"] == phase
            and (p["slot"], p["panel"], p["arm"], p["block"]) == (slot, name, arm, block),
            where + " assignment",
        )
        require(p["status"] == "ok" and p["exit_code"] == 0, where + " process")
        panel = registry["control"]["plan"][name]
        check_worker(body, panel, arm, registry["sizes"][name], p["wall_ns"], where)
        record[arm] = body
        if len(record) == len(ARMS):
            check_contrasts(record, where)
            record.clear()
        inventory[f"{slot:04d}/measurement.json"] = digest(p)
        inventory[f"{slot:04d}/stdout"] = digest(body)
        inventory[f"{slot:04d}/stderr"] = sha256(b"").hexdigest()
    # The separate pilot was never part of the original capture seal.
    if not pilot:
        require(digest(inventory) == CAPTURE, "capture seal")


def verify(registry, rows, pilot):
    panels = check_plan(registry)
    check_rows(registry, pilot, pilot=True)
    check_rows(registry, rows)
    measured, summary = score(rows, panels)
    require(digest(measured) == CALLS, "normalized calls")
    require(digest(summary) == SUMMARY, "registered summary")
    return measured, summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="check the relevant sources at " + REVISION)
    output = cli.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="emit the original complete summary")
    output.add_argument("--calls", action="store_true", help="emit the original normalized calls")
    output.add_argument("--diagnostics", action="store_true", help="emit post hoc subsets and outliers")
    args = cli.parse_args()
    if args.source:
        check_source(args.source)
    registry, rows, pilot = load()
    measured, summary = verify(registry, rows, pilot)
    if args.json or args.calls:
        sys.stdout.buffer.write(canonical(summary if args.json else measured))
        return
    extra = diagnostics(rows, measured, registry["control"]["plan"], summary)
    if args.diagnostics:
        sys.stdout.buffer.write(canonical(extra))
    else:
        show(summary, extra)


if __name__ == "__main__":
    main()
