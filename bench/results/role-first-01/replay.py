"""Verify and replay First against matched indexed and gap readers from its recorded outputs."""

import argparse
import gzip
import json
import sys
from collections import Counter
from hashlib import file_digest, sha256
from pathlib import Path

from first_stats import ARMS, DESIGN, DETAIL, diagnostics, score, show

HERE = Path(__file__).resolve().parent
REVISION = "05b37f5242447c6c0c643af0c31200414060f83e"
PLAN = "76ab87730d6d057d0736490f69b8a3daa285427679a16902dd62e04fe861cdc5"
INITIAL = "c3ee606534ef9d92e7ed01222e0551db5e9a1ab4cf12543e9dc33309bf4a33da"
CAPTURE = "bca0ccad311d57955807c256317072cf48371c0c705afaeef3aa0060548452ea"
PRICES = "d35cb5c31a95e84b74da0dac61363f9ab862990eb66e7cade9da1e19490125d5"
CALLS = "b5646598d6a0ce65706fe18730a02b2dfaf202e8223ba0c3ded371745f31d00c"
SUMMARY = "ed9e83a2c0ab2ae002d04b532c6b1090a5f6bfdac6bc6302ed7095a9792a0044"
REFERENCE = "469ed8f9fdc16eb4a8423cdfe4fe233aeb35cf01e12bf7de9c30ed3efd921eca"
SOURCES = {
    "trial/reach.rs": "264321b20fbc634a520428f6445547b2dc60b3e517ae977f12f9b2d39854edaa",
    "hybrid/reach/search.rs": "29227582213ceceac8528b3c89df2cc336422f33e7ad46c7a2b862341eae039b",
    "hybrid/reach/row.rs": "216cef563230aa678e4b84c919fc8f1ff952bb12bd1e37c71200a6ea4a8ebb5b",
    "hybrid/reach/row/record.rs": "3831d176ea2b94504d216bfa9e419a4d07fe52e123497f0111ab95106d9db8d4",
    "hybrid/reach/mod.rs": "155e2ceccbc6a67fdc3fbde0cf5ea0e0b5b270af28174070d8f32209f1a5883a",
    "hybrid/reach/tests/first.rs": "1f9df3f4430790b9f98c8e2f46805ac75934d4d2198f32854d9a04b3b930f9fb",
    "hybrid/reach/witness.rs": "d479e73504ee080f1176836cfecef6e50ec95ba7c9573552a6c6ce7843a96e51",
    "hybrid/reach/memo.rs": "cebd8a936837867d65251b0207f19415e70d9d861487430d8afbdf2b14929c76",
    "hybrid/reach/row/gaps.rs": "75a473c78b0baf33b19227c70f32132052f59b75a4076d4a62db786b4cc475c7",
    "trial/resources.py": "6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6",
}
LIMIT = 131_072
REJECTION = 'Error: Custom { kind: InvalidInput, error: "reuse requires pending support" }\n'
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
    require(sha256((HERE / "prices.rs").read_bytes()).hexdigest() == REFERENCE, "price oracle source")

    def unpack(name, expected):
        data = gzip.decompress((HERE / name).read_bytes())
        require(sha256(data).hexdigest() == expected, name + " uncompressed digest")
        return data

    registry = unpack("registry.json.gz", "444da5cf5de0ba41edc375d319877051d66de6339e5e9ace3f5bd69f8eadf006")
    rows = unpack("calls.jsonl.gz", "efa83aa7db8293c4b05ae4446a69e991a92526ce9f3d4fd0243342f80c92f49d")
    pilot = unpack("pilots.jsonl.gz", "7c71028bb3e1c9ff6f380bdcd36a7b422867d50e1e66a6b84e5170f30d7faaee")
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


def positive_mass(packet, pin, name):
    """Evaluate the registered nonempty-path product using all ordered endpoint occurrences."""
    require(digest(packet) == pin, name + " query digest")
    require(packet["outer"] == "left", name + " endpoint order")
    mass = hits = 0
    for (_, u), distances in zip(packet["left"], packet["distance"], strict=True):
        for (_, v), d in zip(packet["right"], distances, strict=True):
            require(type(d) is int and d >= 0, name + " distance")
            if d > 0:
                hits += 1
                mass += u * v
    require((mass, hits) == (packet["positive"], packet["pairs"]), name + " weighted answer")
    return mass


def oracle_input(packet, partition):
    """Serialize the positional arguments of the independent triple-based counter."""
    values = [packet["predicate"], int(partition == "joint")]
    for side in ("left", "right"):
        values.append(len(packet[side]))
        for pair in packet[side]:
            values.extend(pair)
    return " ".join(map(str, values)).encode()


def oracle_output(profile):
    """The original reader emits one line per policy in this order."""
    fields = "mass diagonal cells pairs forward reverse f_starts r_starts ends meetings reuse collisions left right"
    lines = []
    for mode in ("Raw", "Marks", "First", "Cover"):
        values = " ".join(str(profile["prices"][mode][k]) for k in fields.split())
        lines.append(f"{mode} Meeting 0 {int(mode != 'Raw')} {values}\n")
    return "".join(lines).encode()


def check_prices(registry, panels):
    rows = registry["prices"]
    require(digest(rows) == registry["plan"]["independent"] == PRICES, "independent price digest")
    require(rows.keys() == panels.keys(), "price coverage")
    for name, item in rows.items():
        panel = panels[name]
        require(
            item["query"] == panel["query"] and item["rows"] == panel.get("rows_digest", item["rows"]),
            name + " oracle inputs",
        )
        mass = positive_mass(registry["packets"][name], item["query"], name)
        prices = item["prices"]
        require(
            prices["Raw"] == panel["expected"]["raw"] and prices["Marks"] == panel["expected"]["guarded"],
            name + " inherited work",
        )
        require(all(v["mass"] == mass and v["diagonal"] == 0 for v in prices.values()), name + " mass")
        ref = prices["Marks"]
        for key in ("First", "Cover"):
            value = prices[key]
            require(
                all(value[k] == ref[k] for k in ("cells", "pairs", "collisions", "left", "right"))
                and value["forward"] == value["reverse"] <= ref["forward"],
                name + " priced rounds",
            )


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
    original = registry["original"]
    require(
        digest(original) == INITIAL
        and all(plan[k] == original[k] for k in plan if k not in ("queries", "algorithm")),
        "pilot plan",
    )
    check_prices(registry, panels)
    requests, initial = {}, {}
    for name, panel in panels.items():
        for arm in ARMS:
            q = request(registry["packets"][name], arm)
            key = f"{name}.{arm}.json"
            requests[key] = digest(q)
            initial[key] = digest(dict(q, reuse="separate"))
        require(requests[name + ".raw.json"] == panel["arms"]["raw"], name + " baseline")
    require(requests == plan["queries"] and initial == original["queries"], "request inventory")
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
    enabled = arm != "raw"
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
    """An index or cache can change physical work within a schedule. First has its own prices."""

    def counters(body):
        search = {k: v for k, v in body["search"].items() if k not in ("work", "peak_records")}
        return body["mass"], search, body["gaps"], body.get("first")

    for a, b in (("GX", "IX"), ("F", "FX")):
        require(counters(record[a]) == counters(record[b]), where + " changed search " + a + "/" + b)
    require(
        record["F"]["search"]["peak_records"] == record["FX"]["search"]["peak_records"],
        where + " learning changed First budget",
    )


def check_worker(body, panel, expected, arm, size, wall, where):
    raw = arm == "raw"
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
    require(("first" in body) == (DESIGN[arm][2] == "First"), where + " First mode")
    if "first" in body:
        extra = body["first"]
        require(
            extra.keys() == {"repeated_heads", "dominated"}
            and all(type(v) is int and v >= 0 for v in extra.values()),
            where + " First counters",
        )
    check_learning(body, arm, where)
    check_gaps(body, arm, panel["partition"], where)


def check_rows(registry, rows, phase=None):
    """Pilot slot numbers deliberately overlap those of the separate calibration."""
    slots = registry["plan"]["slots"]
    indexes = (
        [i for i, (b, n, _) in enumerate(slots) if b == 0 and n in PILOT] if phase else range(len(slots))
    )
    require(len(rows) == len(indexes), "call inventory")
    inventory = {"start.json": digest(registry["start"])}
    group = {}
    for row, slot in zip(rows, indexes, strict=True):
        block, name, arm = slots[slot]
        label = phase or ("calibration" if block == 0 else "scored")
        p = row["process"]
        where = f"{label}/{slot:04d}"
        require(
            row["phase"] == label
            and (p["slot"], p["panel"], p["arm"], p["block"]) == (slot, name, arm, block),
            where + " assignment",
        )
        if label == "pilot01":
            require(
                p["status"] == "failed"
                and p["exit_code"] == 1
                and row["stdout"] == ""
                and row["stderr"] == REJECTION,
                where + " rejected pilot",
            )
            continue
        require(p["status"] == "ok" and p["exit_code"] == 0, where + " process")
        panel = registry["control"]["plan"][name]
        answer = registry["prices"][name]["prices"][DESIGN[arm][2]]
        body = row["worker"]
        check_worker(body, panel, answer, arm, registry["sizes"][name], p["wall_ns"], where)
        group[arm] = body
        if len(group) == len(ARMS):
            check_contrasts(group, where)
            group.clear()
        if phase is None:
            inventory[f"{slot:04d}/measurement.json"] = digest(p)
            inventory[f"{slot:04d}/stdout"] = digest(body)
            inventory[f"{slot:04d}/stderr"] = sha256(b"").hexdigest()
    if phase is None:
        require(digest(inventory) == CAPTURE, "capture seal")


def verify(registry, rows, pilot):
    panels = check_plan(registry)
    size = len(ARMS) * len(PILOT)
    check_rows(registry, pilot[:size], "pilot01")
    check_rows(registry, pilot[size:], "pilot02")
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
    output.add_argument("--prices", action="store_true", help="emit the independent oracle ledger")
    output.add_argument("--oracle-input", metavar="PANEL", help="emit the oracle stdin for one product")
    output.add_argument(
        "--check-oracle",
        nargs=2,
        metavar=("PANEL", "ROWS"),
        help="check the row digest and compare the oracle output on stdin",
    )
    args = cli.parse_args()
    if args.source:
        check_source(args.source)
    registry, rows, pilot = load()
    measured, summary = verify(registry, rows, pilot)
    if args.oracle_input or args.check_oracle:
        name = args.oracle_input or args.check_oracle[0]
        if name not in registry["packets"]:
            cli.error("unknown panel " + name)
        if args.check_oracle:
            profile = registry["prices"][name]
            with Path(args.check_oracle[1]).open("rb") as f:
                require(file_digest(f, "sha256").hexdigest() == profile["rows"], name + " triples")
            require(sys.stdin.buffer.read() == oracle_output(profile), name + " oracle output")
            print("Matched registered triples and all oracle counters for", name)
            return
        part = registry["control"]["plan"][name]["partition"]
        sys.stdout.buffer.write(oracle_input(registry["packets"][name], part))
        return
    for enabled, value in ((args.json, summary), (args.calls, measured), (args.prices, registry["prices"])):
        if enabled:
            sys.stdout.buffer.write(canonical(value))
            return
    extra = diagnostics(rows, measured, registry["control"]["plan"], summary)
    if args.diagnostics:
        sys.stdout.buffer.write(canonical(extra))
    else:
        show(summary, extra)


if __name__ == "__main__":
    main()
