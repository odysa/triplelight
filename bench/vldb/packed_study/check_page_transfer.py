#!/usr/bin/env python3
"""Seal and verify dual bounds, physical upper witnesses and journal reconstruction."""
import argparse
import gzip
import json
from pathlib import Path

import departure_replay
import frame_transfer
import page_forecast
import page_support
from pos_stream import CONTROLS, digest
from stream_certificate import require
from writer_replay import parse as writers

RESULTS = Path(__file__).resolve().parents[2]/"results"
GENERATED = "synthetic-96x512"
PRICING = "ea5be3fb48e39e0a72a80f570ddc10da2ddcb34f"
SUPPORT = "0a50491f3f0f1fd59404eb3b9f56f69011047a03"


def distinct(comparison, transfer):
    """One row per exact descriptor set, even when admissions differ."""
    groups = {}
    decisions = sorted(map(int, transfer["masks"]))
    for bit, label in enumerate(("inline", *frame_transfer.PRICES), -1):
        signature = tuple(m for m in decisions if bit >= 0 and m >> bit & 1)
        row = {k: v for k, v in comparison[label].items() if k != "admitted"}
        require(groups.setdefault(signature, row) == row, "unequal matching placements")
    require(len(groups) == transfer["distinct_placements"], "wrong placement count")
    return groups.values()


def compare(prior_bytes, departure, prices, support, transfer):
    prior = json.loads(prior_bytes)
    page_forecast.validate(prices, prior)
    page_support.check(support, prices)
    require(digest(prior_bytes) == departure["prior_sha256"] == prices["prior_sha256"]
            and digest(json.dumps(prices, indent=2).encode()) == support["prices_sha256"],
            "changed forecast input")
    require(all(departure[k] == prior[k] for k in ("graph", "rows", "input_sha256", "input_bytes"))
            and departure["version"] == departure_replay.VERSION, "wrong departure transcript")
    for row in (prices, support):
        require(row["peak_rss_bytes"] > 0 and row["wall_ns"] > 0 and
                len(bytes.fromhex(row["binary_sha256"])) == 32, "missing worker measurements")
    if transfer:
        require(transfer["rows"] == prior["rows"] and transfer["journal"]["raw"] ==
                {"bytes": prior["input_bytes"], "sha256": prior["input_sha256"]},
                "wrong transfer input")
    reports = page_forecast.parse(prices["raw"], prior["rows"])
    witnesses = writers(prior["raw"], prior["rows"])
    byte_duals = departure_replay.parse(departure["raw"], prior)
    comparisons = {}
    for name, models in reports.items():
        witness = witnesses[name]
        accepted = witness["scalar"]["accepted"]
        if transfer:
            scan = transfer["scans"][name]
            require(scan["chains"] == witness["bound"]["chains"] and
                    scan["stored"] + 36*(prior["input_bytes"]//8) == models[0, 0]["mass"],
                    "changed mass or chains")
            if name != "inline":
                approved = f"pos_price scenario={name} ordered={str(bool(accepted)).lower()} "
                require(any(line.startswith(approved) for line in transfer["records"]),
                        "different admission")
        departure_bound = max(row["lower"] for row in byte_duals[name].values())
        comparison = comparisons[name] = {"admitted": bool(accepted), "bytes": departure_bound,
                                          "feasible": witness["pool"]["runs"]}
        for staged, label in enumerate(("direct", "staged")):
            inline, floor = [models[tax, staged] for tax in (0, 512)]
            comparison[label] = [inline["cap"], inline["lower"], floor["lower"]]
        upper = comparison["feasible"]
        require(max(comparison["direct"]) <= max(comparison["staged"]) <= upper
                and departure_bound <= upper, "bound exceeds page witness")
    return comparisons


def encoded(prices, support, scans):
    data = dict(pricing_revision=PRICING, verifier_revision=SUPPORT,
                prices=prices, support=support, scans=scans)
    return gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)


def run(directory, source=None, replay=None):
    summary = {}
    unique = []
    if source:
        directory.mkdir()
    for name in (*CONTROLS, GENERATED):
        journal = RESULTS/"vldb-pos-journal-v1"/name if name != GENERATED else None
        data = RESULTS/"vldb-pos-forecast-v1"/(name+".json")
        prior = data.read_bytes()
        require(json.loads(prior)["graph"] == name, "changed input name")
        departure = json.loads((RESULTS/"vldb-pos-departure-v1"/data.name).read_bytes())
        transfer = None
        if journal:
            transfer = frame_transfer.reconstruct(journal/"frames.gz", json.loads(prior)["rows"])
            frame_transfer.authenticate(transfer, journal/"receipt.json")
        archive = directory/(name+".json.gz")
        scans = transfer["scans"] if transfer else None
        if source:
            prices = json.loads((source/(name+".prices.json")).read_bytes())
            support = json.loads((source/(name+".support.json")).read_bytes())
        else:
            saved = json.loads(gzip.decompress(archive.read_bytes()))
            require(saved["pricing_revision"] == PRICING and saved["verifier_revision"] == SUPPORT
                    and saved["scans"] == scans, "source or reconstructed statistics changed")
            prices, support = saved["prices"], saved["support"]
        summary[name] = compare(prior, departure, prices, support, transfer)
        if transfer:
            unique.extend(distinct(summary[name], transfer))
        if source:
            with archive.open("xb") as f:
                f.write(encoded(prices, support, scans))
        if replay:
            from tempfile import TemporaryDirectory
            trial = page_forecast.run(replay[0], data, journal)
            with TemporaryDirectory() as tmp:
                report = Path(tmp)/"prices.json"
                report.write_text(json.dumps(trial, indent=2))
                checker = page_support.run(replay[1], report, journal/"frames.gz" if journal else None)
            require(prices["raw"] == trial["raw"] and support["raw"] == checker["raw"],
                    "support replay changed")
    manifest = directory/"summary.json"
    if source:
        with manifest.open("x") as out:
            json.dump(summary, out, indent=2)
    else:
        require(summary == json.loads(manifest.read_bytes()), "comparison changed")
    totals = dict(distinct=len(unique), feasible=sum(v["feasible"] for v in unique),
                  departure=sum(v["bytes"] for v in unique),
                  staged=sum(max(v["staged"]) for v in unique),
                  direct=sum(max(v["direct"]) for v in unique),
                  closed=sum(v["feasible"] == max(v["staged"]) for v in unique))
    return summary, totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--record", type=Path)
    action.add_argument("--replay", type=Path, nargs=2, metavar=("PRIMARY", "SUPPORT"))
    args = parser.parse_args()
    cases, stats = run(args.directory, args.record, args.replay)
    print("journals", len(CONTROLS), "generated", 1,
          "models", 4*sum(map(len, cases.values())))
    print(json.dumps(stats))
