"""Verify and replay the bounded role-learning ablation from its recorded outputs."""

import argparse
import gzip
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from memo_stats import ARMS, DETAIL, LEARN, diagnostics, score, show

HERE = Path(__file__).resolve().parent
REVISION = "24af6764cf6773a4fd192569e68f1374ccd5f6c5"
PLAN = "30a878d4dc4ab785a0f38c53c307c206da19818c7bf188ebf7678b292e0459e3"
CAPTURE = "febf6a4e25e9bbda2c99f0deb83939da0527121160f081a38c43413ad399eeab"
CALLS = "5dbdb3e0e0ab5be0eaa81085ba7c42b7f6c1260fea7d5af8e72cf34e9d073e01"
SUMMARY = "335ab1091f1f9d775ed7560fee659ca0cdca1ed397a4e2a268c7f7833a4b0e48"
SOURCES = {
    "trial/reach.rs": "8ea118633f40c63f17c0a45d837a180022c6ed5185b1b4673ce7ec5b52918dca",
    "trial/resources.py": "6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6",
    "hybrid/reach/mod.rs": "c39c41a5489c5c63ddc323f5fbbf19f4733e9cd207c6bc8f0e222d4ef9dd828e",
    "hybrid/reach/memo.rs": "077220d6b165a82969a19944d10d4f40d829aeefad3d7b8156eead21d6187f87",
    "hybrid/reach/row.rs": "062f17a32172d637af4c9e978bd1b9ed90bd25357b76984b491f543f2d813b05",
}
LIMIT = 131_072
# The first order is a separate calibration. The following ten balance arm position and carryover.
ORDERS = "01234 01423 12034 23140 34201 40312 32410 43021 04132 10243 21304".split()
PILOT = (
    "role-hub-128",
    "role-expanded",
    "role-citations",
    "role-alias-8192",
    "joint-collision",
    "joint-citations",
)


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

    registry = unpack("registry.json.gz", "9bbef481c6c65364bbd05da05f84cab8259c8a1ba8161ea3ff52f3b9d6f81f53")
    rows = unpack("calls.jsonl.gz", "d5809b5c1d02341f9cdc4f6222ea6d25f3daca9a18d8a0bc638926b011d1f4ef")
    pilot = unpack("pilot.jsonl.gz", "f6b1450b97f742e147434a8bfdc5d5c06e3c5a6f4c44f171b5227e8fd9a7c0e9")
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
        projection="Raw" if arm == "raw" else "Stream",
    )
    if arm != "raw":
        q["guard"] = "selected"
    if arm in LEARN:
        q["learn"] = [LEARN[arm], LIMIT]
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
    require(("learning" in body) == (arm in LEARN), where + " learning mode")
    if arm not in LEARN:
        return
    t, search = body["learning"], body["search"]
    require(t["requested"] == [LEARN[arm], LIMIT], where + " request")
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
    require(arm != "R" or t["span_hits"] == 0, where + " span")
    require(arm == "S" or t["unique"] == t["headers"] == t["header_bytes"] == 0, where + " singleton")
    require(t["headers"] <= t["unique"], where + " mixed rows")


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
        and body["projection"] == ("Raw" if raw else "Stream")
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
    require(("selection" in body) != raw, where + " selection")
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


def check_rows(registry, rows, *, pilot=False):
    slots = registry["plan"]["slots"]
    indexes = (
        [i for i, (b, n, _) in enumerate(slots) if b == 0 and n in PILOT] if pilot else range(len(slots))
    )
    require(len(rows) == len(indexes), "call inventory")
    inventory = {"start.json": digest(registry["start"])}
    policy = {}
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
        if arm != "raw":
            events = {k: v for k, v in body["search"].items() if k != "work"}
            observed = (events, body["mass"], body["selection"])
            require(policy.setdefault((block, name), observed) == observed, where + " policy changed")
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
