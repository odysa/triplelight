"""A second conditional width bound and reverse-role cold traffic audit, preserving the first search."""

import argparse
import csv
from hashlib import sha256
import io
from pathlib import Path

from duplex_inputs import records, require
from duplex_cut import Network, credits, scan
from duplex_report import placement
from demand_barrier import summarize
from demand_inputs import Scene
from audit import archive, unpack
from yago_cases import encoded


def bounds(pair, trial, ledger, certificates):
    record = trial["services"]["raw"]
    first = tuple(map(frozenset, ledger[record["floor_choice"]]))
    current = tuple(map(frozenset, ledger[record["mixed"]]))
    initial, names = scan(pair, first, "floor")
    require(initial == record["floor"] and scan(pair, current)[0] == record["best"], "wrong branch input")
    output = dict(shape=trial["shape"], q=trial["q"], call=trial["call"],
                  original=record["best"], upper=record["upper"], floor=initial,
                  base_cuts=record["cuts"], gap_before=record["gap"])
    ceiling = record["upper"]
    incumbent = record["best"]
    if names:
        rebates = credits(pair, names)
        proof, _ = Network(pair, rebates).solve("floor", {})
        actual = scan(pair, proof.chosen)[0]
        require(actual <= proof.gain and incumbent <= proof.gain, "invalid credit bound")
        output.update(rebates=[[r, i, v] for (r, i), v in sorted(rebates.items())],
                      alternative=proof.gain, achieved=actual, nodes=proof.nodes, arcs=proof.arcs,
                      selection=placement(proof.chosen, certificates))
        ceiling = min(ceiling, proof.gain)
        incumbent = max(incumbent, actual)
    require(incumbent <= ceiling, "contradictory bounds")
    return dict(output, result=incumbent, gap_after=ceiling-incumbent)


def barriers(profile):
    strict = profile.problem("scan", (1000, 1000), 64)
    adjacent = profile.problem("scan", (1000, 1000), 64, True)
    result = {}
    for role, title in enumerate(("pos", "osp")):
        side = strict[role]
        item = Scene(side.local, side.lengths, side.offers, frozenset())
        fixed = dict(scatter=list(range(len(side.local))), links=sorted(side.links))
        rotated = dict(fixed, links=sorted(adjacent[role].links))
        result[title] = dict(strict=summarize(item, fixed, "strict"),
                             adjacent=summarize(item, rotated, "strict"),
                             unlimited=summarize(item, rotated, "unlimited"))
    return result


def analyze(data, first):
    checks = {}
    for name, profile in records(data):
        before = first[name]
        certificates = {}
        rows = []
        for trial in before["cells"]:
            pair = profile.problem(trial["shape"], trial["q"], trial["call"])
            rows.append(bounds(pair, trial, before["ledger"], certificates))
        checks[name] = dict(barriers=barriers(profile), rows=rows, ledger=certificates)
    return dict(scores=sha256(encoded(first)).hexdigest(), checks=checks)


def table(result):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("graph", "shape", "pos_weight", "osp_weight", "call", "base_cuts", "floor_bound",
                     "first_lower", "first_upper", "gap_before", "rebated_ranks", "credit_bound",
                     "credit_witness", "best_gain", "gap_after"))
    for name, check in sorted(result["checks"].items()):
        for row in check["rows"]:
            writer.writerow((name, row["shape"], *row["q"], row["call"], row["base_cuts"], row["floor"],
                             row["original"], row["upper"], row["gap_before"], len(row.get("rebates", [])),
                             row.get("alternative", ""), row.get("achieved", ""), row["result"], row["gap_after"]))
    return out.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pack", action="store_true")
    args = parser.parse_args()
    source = args.folder / "profile.json.gz"
    journal = args.folder / "scores.json.gz"
    ledger = args.folder / "certificates.json.gz"
    output = args.folder / "certificates.csv"
    result = analyze(unpack(source), unpack(journal))
    if args.pack:
        archive(result, ledger)
        with output.open("xb") as stream:
            stream.write(table(result))
    else:
        require(encoded(unpack(ledger)) == encoded(result), "changed proofs")
        require(output.read_bytes() == table(result), "changed proof table")
    for name, check in result["checks"].items():
        print(name, len(check["rows"]), "scenarios", sum(r["gap_after"] > 0 for r in check["rows"]), "open")
