"""Replay exact donor choices and distinguish static byte costs from measured time."""
import argparse
import csv
from fractions import Fraction
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path

from donor_choice import envelope, independent, optimal, price
from donor_data import unpack
from donor_runs import MAX_DESCRIPTORS, MAX_PAYLOAD, describe, lane_keys
from prepare import require
from request_cost import replay as check_previous


def decisions(offers, lengths, call):
    """For a mixture of cold and fully resident donor scans, charge only the cold fraction."""
    table = []
    for numerator in range(5):
        row = {"cold_share": str(Fraction(numerator, 4))}
        for reuse, solve in ((False, independent), (True, optimal)):
            chosen = solve(offers, lengths, call, numerator, 4)
            point = price(chosen, lengths, call, reuse=reuse)
            # Keep the cold gain separate from the probability-weighted objective.
            point["cold_gain"] = point.pop("gain")
            point["expected_gain"] = str(Fraction(point["saved"] * 4 - numerator * point["charged"], 4))
            row["reuse" if reuse else "separate"] = point
        table.append(row)
    chosen = optimal(offers, lengths, call)
    return dict(best=table,
                cold_choice=[[o.pos, o.saved, o.first, o.last] for o in chosen],
                fixed_independent=price(offers, lengths, call, reuse=False),
                fixed_reuse=price(offers, lengths, call, reuse=True))


def summarize(root, archive):
    data = json.loads(gzip.decompress(archive))
    allowed = {"donors", "unpriced", "lanes"}
    require(data.keys() in (allowed, allowed | {"preflight"}), "unexpected campaign")
    meta, offers, existing, lanes, checks = unpack(root, data)
    pos, osp = meta["pos"], meta["osp"]
    # This empirical accounting and the multiplicity bound assume full POS
    # and OSP frames. Enumeration itself also considers the short last block.
    require(all(o.pos + 1 < len(pos) and o.last + 1 < len(osp) for o in offers), "short candidate or donor")
    output = io.StringIO()
    chart = csv.writer(output, lineterminator="\n")
    chart.writerow(["domain", "call", "cold_share_boundary", "saved_bytes", "cold_charge", "descriptors"])
    summary = dict(sha256=sha256(archive).hexdigest(), checks=checks, preflight="preflight" in data,
                   max_descriptors=MAX_DESCRIPTORS, max_payload=MAX_PAYLOAD)
    for name, group in (("AS", existing), ("all", offers)):
        section = summary[name] = dict(sharing=describe(group, pos, osp, lane_keys(lanes)))
        for call in (0, 64):
            model = decisions(group, osp, call)
            points = list(envelope(group, osp, call))
            require(all(a[0] < b[0] for a, b in zip(points, points[1:])), "nonmonotone boundaries")
            for p, line in points:
                chart.writerow([name, call, str(p), *line])
            section[str(call)] = dict(model, breakpoints=len(points) - 1)
    return {"donor-prices.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
            "donor-frontier.csv": output.getvalue()}


def replay(root, source=None):
    check_previous(root)
    path = root / "donor-prices.json.gz"
    if source:
        def read(name):
            return list(map(json.loads, (source / (name + ".jsonl")).read_bytes().splitlines()))
        data = {name: read(name) for name in ("donors", "unpriced", "lanes")}
        if (source / "donors-invalid-arguments.jsonl").exists():
            data["preflight"] = read("donors-invalid-arguments")
        archive = gzip.compress(json.dumps(data, separators=(",", ":"), sort_keys=True).encode(), mtime=0)
    else:
        archive = path.read_bytes()
    files = summarize(root, archive)
    if source:
        require(not path.exists() and not any((root / name).exists() for name in files), "preserve prior run")
        path.write_bytes(archive)
        for name, text in files.items():
            (root / name).write_text(text)
    for name, text in files.items():
        require((root / name).read_text() == text, "stale " + name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--seal", type=Path)
    args = parser.parse_args()
    replay(args.root, args.seal)
