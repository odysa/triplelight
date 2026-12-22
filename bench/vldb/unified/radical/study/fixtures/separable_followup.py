"""Paired storage and stable-merge comparisons on the existing training panel."""
import argparse
from itertools import product
import json
from pathlib import Path
import shutil
import struct
import tempfile

from axial_panel import audit, campaign, clean, guard, stats
from separable_panel import CASES, INPUTS, SCRIPTS, TEST, rss
from separable_wire import require, shuffled
from separable_audit import MODES, verify

PIN = "4880ffa27366b164874792391ad1f9f39bde23c5"
EARLIER = "d071ab65d8c9070defbe8bd61256132f9d176cdc961875883b97ec2bfe969684"
HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent.parent / "results/separable/check.jsonl"
TOOLS = (*SCRIPTS, "separable_audit.py", "separable_followup.py", "translated_mask.py")
STAGES = ("build", "open", "check", "check-stable")


def metadata(executable):
    return dict(schema="separable-transfer-1", source=PIN, prior=EARLIER,
                inputs=INPUTS, worker=executable, timeout=campaign.TIMEOUT,
                cap=campaign.MAXFILE, scripts={name: audit.digest(HERE/name) for name in TOOLS})


def baseline():
    require(audit.digest(ORIGINAL) == EARLIER, "earlier ledger")
    meta, *rows, _ = map(json.loads, ORIGINAL.read_text().splitlines())
    require(meta["meta"]["inputs"] == INPUTS, "inputs")
    previous = {item["graph"]: item for item in rows if item["rule"] == "greedy"}
    require(tuple(previous) == CASES, "source list")
    return previous


def collect(args, item, temp):
    graph, mode = item["graph"], item["rule"]
    item["free"] = guard(temp)
    source = campaign.physical(args.sources, graph)
    if graph == TEST:
        source = temp/"raw"
        source.write_bytes(shuffled())
    require(audit.digest(source) == INPUTS[graph], "source")
    path = temp/"image"
    for stage, tail in zip(STAGES, ([mode, source, path], [path],
                                    [source, path], [source, path])):
        guard(temp)
        if stage != "build" and not path.exists():
            item[stage] = dict(error="unavailable")
            continue
        try:
            item[stage] = campaign.command([args.worker, stage, *tail])
        except (OSError, ValueError) as error:
            item[stage] = dict(error=clean(error))
        if stage == "build" and path.exists():
            item["image"] = audit.digest(path)
            item["bytes"] = path.stat().st_size
    guard(temp)
    if "image" in item:
        require(item["image"] == audit.digest(path), "image changed")
        if "error" not in item["build"]:
            item["audit"] = verify(path.read_bytes(), source, mode)
    require(audit.digest(source) == INPUTS[graph], "source after check")
    item["driver_peak"] = rss()


def validate(v, prior):
    for stage in STAGES:
        receipt = v[stage]
        require("error" not in receipt, f"failed {stage}")
        require(0 < receipt["peak"] < audit.RSS, "worker RSS")
        for field in ("forest", "size"):
            require(receipt["counters"][field] == v["audit"][field], "geometry")
    require(0 < v["driver_peak"] < audit.RSS, "driver RSS")
    require(v["free"] > audit.RESERVE+campaign.MAXFILE, "floor")
    require(len(v["image"]) == 64 and 0 < v["bytes"] <= campaign.MAXFILE, "file")
    mode = v["rule"]
    record = v["audit"]
    f, layout, tr, b = (record[k] for k in ("forest", "size", "translation", "branches"))
    require(f["rows"] == prior["oracle"]["forest"]["rows"], "count")
    require(f["packets"]+b["internal"] == f["rows"] and b["live"] == f["explicit"],
            "slot count")
    require(sum(layout.values()) == v["bytes"], "bytes")
    require(layout["navigation"] == 32*f["pages"] + 8 + b["slots"] + b["roots"]
            + b["occupancy"], "navigation")
    require(layout["payload"] == 24*f["pages"] + sum(record["payload"][i] for i in "spo"),
            "role payload")
    if mode.startswith("leading"):
        require(f["packets"] <= prior["oracle"]["forest"]["packets"], "relaxation")
    else:
        require(prior["oracle"]["forest"] == f, "legacy topology")
        require(b["transposed"] == 0, "partial strict branch")
    if mode == "greedy":
        require(v["image"] == prior["image"], "old image")
        require(v["check"]["counters"] == prior["check"]["counters"], "old work")
    if mode not in ("greedy", "leading"):
        effort = v["build"]["counters"]["translation"]
        require(all(effort[k] == x for k, x in tr.items()), "planner accounting")
        require(effort["high_water"] <= 130, "peak states")
        require(effort["comparisons"] <= effort["searches"]*4096, "carry inspection budget")
        require(effort["events"] <= effort["searches"]*64*132, "transition budget")
    eager = v["check"]["counters"]
    stable = v["check-stable"]["counters"]
    sizes = stable["cursors"]
    require(sizes["rows"] > sizes["two"] > sizes["one"] > 0, "head sizes")
    require(sorted(stable) == sorted([*eager, "cursors"]), "stage fields")
    for key, before in eager.items():
        after = stable[key]
        if key.startswith("limit"):
            require(after["rows"] == after["decoded"] <= min(7, before["decoded"]), "limit")
            require(after["read_bytes"] <= before["read_bytes"], "limit reads")
            for counter in ("rows", "sorted", "buffered"):
                require(before[counter] == after[counter], "pending candidates")
        else:
            require(before == after, f"complete {key}")
    for i in range(6):
        require(eager[f"order{i}"]["rows"] == f["rows"], "missing output")
        require(eager[f"tail{i}"]["rows"] == prior["check"]["counters"][f"tail{i}"]["rows"],
                "largest tail")
        for j in range(3):
            key = f"limit{i*3+j}"
            require(eager[key]["rows"] == prior["check"]["counters"][key]["rows"], "limit rows")


def run(args):
    require(shutil.disk_usage(args.ledger.parent).free > 16 << 30, "start reserve")
    prior = baseline()
    with args.ledger.open("x") as out:
        def save(t):
            print(json.dumps(t, separators=(",", ":")), file=out, flush=True)

        save(dict(start=campaign.now(), meta=metadata(audit.digest(args.worker))))
        for graph, mode in product(CASES, MODES):
            item = dict(start=campaign.now(), graph=graph, rule=mode)
            try:
                with tempfile.TemporaryDirectory(dir=args.ledger.parent) as temp:
                    collect(args, item, Path(temp))
                    validate(item, prior[graph])
            except (OSError, ValueError, IndexError, KeyError, struct.error) as error:
                item["error"] = clean(error)
            save(item)
        save(dict(stop=campaign.now(), worker=audit.digest(args.worker)))


def limits(v, stable, counter):
    records = v["check-stable" if stable else "check"]["counters"]
    return sum(records[f"limit{i}"][counter] for i in range(18))


def compare(evidence):
    for graph, prefix in product(CASES, ("", "leading-")):
        label = "leading" if prefix else "greedy"
        keys = (label, prefix+"anchors", prefix+"optimal")
        if any((graph, k) not in evidence for k in keys):
            continue
        a, b, c = (evidence[graph, k] for k in keys)
        require(a["bytes"] >= b["bytes"] >= c["bytes"], "size monotonicity")
        for v in (b, c):
            e = v["build"]["counters"]["translation"]
            require(v["audit"]["forest"] == a["audit"]["forest"], "changed grammar")
            require(e["saved"] == a["bytes"]-v["bytes"], "saved bytes")
            require(e["beyond_anchors"] == b["bytes"]-v["bytes"], "extra savings")


def review(ledger):
    prior = baseline()
    header, *entries, tail = map(json.loads, ledger.read_text().splitlines())
    require(header["meta"] == metadata(tail["worker"]), "ledger identity")
    print("graph rule bytes packets partial full_reads tail_reads probe_reads "
          "early_reads stable_reads early_decodes stable_decodes")
    verified = {}
    for (graph, rule), v in zip(product(CASES, MODES), entries, strict=True):
        require((graph, rule) == (v["graph"], v["rule"]), "ledger order")
        if "error" in v:
            print(graph, rule, "refusal", v["error"])
            continue
        validate(v, prior[graph])
        verified[graph, rule] = v
        print(graph, rule, v["bytes"], v["audit"]["forest"]["packets"],
              sum(v["audit"]["branches"]["partial_"+k] for k in "spo"),
              *(stats(v, k, "read_bytes") for k in ("order", "tail", "probe")),
              *(limits(v, stable, counter) for counter in ("read_bytes", "decoded")
                for stable in (False, True)))
    compare(verified)
    print("cases", len(entries), "verified", len(verified), "refused", len(entries)-len(verified))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--sources", type=Path)
    args = parser.parse_args()
    if bool(args.worker) != bool(args.sources):
        parser.error("supply --worker and --sources together")
    if args.worker:
        run(args)
    review(args.ledger)


if __name__ == "__main__":
    main()
