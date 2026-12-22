"""Freeze the direct-grammar comparison and audit successful or refused trials."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import platform
import resource
import shutil
import struct
import tempfile

from axial_panel import SOURCES, audit, campaign, clean, guard, stats
from separable_wire import MODES, require, shuffled, verify


HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent / "results/axial/check.jsonl"
PREVIOUS = "565cc3dff873068a648d83e06422de3db26d55f3e6372a2cae1c09308baf8fe7"
PIN = "f527853833ef8d13e64e7accaf87d1c3ca6c4ef7"
TEST = "shuffled"
CASES = (*SOURCES, TEST)
INPUTS = {key: audit.PANELS[key][0] for key in SOURCES}
INPUTS[TEST] = "3ee5b4eb5dddba5e085a2a8d94a09e7c561e1963f951ba6bfd10784c7f65a9f2"
SCRIPTS = ("separable_wire.py", "separable_panel.py", "axial_panel.py",
           "axial_wire.py", "head_pairs/audit.py", "head_pairs/campaign.py")
STEPS = ("build", "open", "check")


def header(worker):
    return dict(schema="separable-training-1", worker=worker, source=PIN, prior=PREVIOUS,
                inputs=INPUTS, timeout=campaign.TIMEOUT, cap=campaign.MAXFILE,
                scripts={key: audit.digest(HERE/key) for key in SCRIPTS})


def reference():
    require(audit.digest(BASE) == PREVIOUS, "previous evidence")
    meta, *entries, _ = map(json.loads, BASE.read_text().splitlines())
    require(meta["meta"]["inputs"] == {s: INPUTS[s] for s in SOURCES}, "input identity")
    keep = {item["graph"]: item for item in entries if item["rule"] == "universal"}
    require(list(keep) == list(SOURCES), "comparison arms")
    return keep


def rss():
    multiplier = 1 if platform.system() == "Darwin" else 1024
    return multiplier * resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def trial(args, temp, entry):
    key, mode = entry["graph"], entry["rule"]
    entry["free"] = guard(temp)
    image = temp / "image"
    if key == TEST:
        raw = temp / "shuffled"
        raw.write_bytes(shuffled())
    else:
        raw = campaign.physical(args.sources, key)
    require(audit.digest(raw) == INPUTS[key], "input")
    for action, tail in zip(STEPS, ([mode, raw, image], [image], [raw, image])):
        guard(temp)
        if action != "build" and not image.exists():
            entry[action] = dict(error="image unavailable")
            continue
        try:
            entry[action] = campaign.command([args.worker, action, *tail])
        except (OSError, ValueError) as error:
            entry[action] = dict(error=clean(error))
        if action == "build" and image.exists():
            entry["image"] = audit.digest(image)
            entry["bytes"] = image.stat().st_size
    guard(temp)
    if "image" in entry:
        require(entry["image"] == audit.digest(image), "modified image")
        if "error" not in entry["build"]:
            entry["oracle"] = verify(image.read_bytes(), raw, mode)
    require(audit.digest(raw) == INPUTS[key], "input after run")
    entry["driver_peak"] = rss()


def validate(item, prior):
    for action in STEPS:
        stage = item[action]
        require("error" not in stage, f"refused {action}")
        require(0 < stage["peak"] < audit.RSS, "resident memory")
        for field in ("forest", "size"):
            require(item["oracle"][field] == stage["counters"][field], f"{field} disagrees")
    require(0 < item["driver_peak"] < audit.RSS, "driver memory")
    require(item["free"] > audit.RESERVE + campaign.MAXFILE, "free space")
    require(len(item["image"]) == 64 and 0 < item["bytes"] <= campaign.MAXFILE, "image")
    oracle = item["oracle"]
    forest, costs, size = (oracle[key] for key in ("forest", "costs", "size"))
    rows, pages = forest["rows"], forest["pages"]
    require(rows > 0 and pages == (rows + 63)//64, "page count")
    require(sum(size.values()) == item["bytes"], "image length")
    require(sum(oracle["hist"].values()) == forest["packets"] and
            sum(int(k)*v for k, v in oracle["hist"].items()) == rows, "packet sizes")
    require(costs["live"] == forest["explicit"] <= costs["stored"] <= costs["internal"],
            "label accounting")
    require(costs["internal"] == rows-forest["packets"], "slot count")
    require(costs["s_collapsed"] == costs["internal"], "canonical direction")
    require(sum(costs[k] for k in ("s", "p", "o")) + 24*pages == size["payload"],
            "ID budget")
    directory = 8*(pages+1)
    markers = 24*pages + costs["root_bytes"] + costs["occupancy"]
    require(costs["split_bits"] + costs["sign_bits"] == 8*costs["stored"] and
            costs["stored"] + directory + markers == size["navigation"], "direction budget")
    require(size["replicas"] == 0 and size["framing"] == 16+3*pages, "framing")
    if prior:
        require(rows == prior["build"]["counters"]["geometry"]["rows"], "comparison count")
    counters = item["check"]["counters"]
    for i in range(6):
        full, tail, probe, boxes = (counters[f"{q}{i}"] for q in ("order", "tail", "probe", "boxes"))
        require(full["decoded"] == full["rows"] == rows, "full traversal")
        require(full["sorted"] == (0 if i == 0 else rows), "priority updates")
        require(full["buffered"] == (0 if i == 0 else rows+pages), "header snapshots")
        require(probe["rows"] == tail["rows"] == tail["decoded"] > 0, "tail")
        require(probe["decoded"] == 3 and boxes["decoded"] == 0, "direct operations")
        if prior:
            require(tail["rows"] == prior["check"]["counters"][f"tail{i}"]["rows"],
                    "comparison tail")
        for part in (tail, probe, boxes):
            require(part["sorted"] == part["buffered"] == 0, "direct scratch")
        for j in range(3):
            limit = counters[f"limit{i*3+j}"]
            require(0 < limit["rows"] <= min(7, limit["decoded"]), "short range")


def run(args):
    require(shutil.disk_usage(args.ledger.parent).free > 16 << 30, "start guard")
    baseline = reference()
    require(sha256(shuffled()).hexdigest() == INPUTS[TEST], "synthetic source")
    with args.ledger.open("x") as out:
        def save(record):
            print(json.dumps(record, separators=(",", ":")), file=out, flush=True)

        save(dict(start=campaign.now(), meta=header(audit.digest(args.worker))))
        for key, mode in product(CASES, MODES):
            entry = dict(graph=key, rule=mode, start=campaign.now())
            try:
                with tempfile.TemporaryDirectory(dir=args.ledger.parent) as root:
                    trial(args, Path(root), entry)
                    validate(entry, baseline.get(key))
            except (KeyError, IndexError, OSError, ValueError, struct.error) as error:
                entry["error"] = clean(error)
            save(entry)
        save(dict(stop=campaign.now(), worker=audit.digest(args.worker)))


def review(path):
    baseline = reference()
    meta, *entries, end = map(json.loads, path.read_text().splitlines())
    require(meta["meta"] == header(end["worker"]), "ledger identity")
    print("graph mode rows bytes payload navigation packets active stored Pdrop Odrop "
          "all_reads tail_reads probe_reads limit_decoded build_rss open_rss check_rss")
    passed = 0
    for (key, rule), item in zip(product(CASES, MODES), entries, strict=True):
        require((key, rule) == (item["graph"], item["rule"]), "trial order")
        if "error" in item:
            print(key, rule, "refusal", item["error"])
            continue
        validate(item, baseline.get(key))
        oracle = item["oracle"]
        forest, cost, size = (oracle[k] for k in ("forest", "costs", "size"))
        checks = item["check"]["counters"]
        print(key, rule, forest["rows"], item["bytes"], size["payload"], size["navigation"],
              forest["packets"], cost["live"], cost["stored"], cost["p_collapsed"],
              cost["o_collapsed"], *(stats(item, k, "read_bytes") for k in ("order", "tail", "probe")),
              sum(checks[f"limit{i}"]["decoded"] for i in range(18)),
              *(item[step]["peak"] for step in STEPS))
        passed += 1
    print("cases", len(entries), "verified", passed, "refused", len(entries)-passed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--sources", type=Path)
    args = parser.parse_args()
    if bool(args.worker) != bool(args.sources):
        parser.error("supply --worker with --sources")
    if args.worker:
        run(args)
    review(args.ledger)


if __name__ == "__main__":
    main()
