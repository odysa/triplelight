"""Check 96 retained and released width controls and all 24 signed boundary attempts."""

from argparse import ArgumentParser
from base64 import b64decode, b64encode
from collections import Counter
import gzip
from io import BytesIO
from itertools import product
import json
from pathlib import Path

from . import role_front_width as front, role_sides_width as prior, role_terminal_caps as caps
from .role_costs import require
from .role_guard_native import canonical
from .role_prices import digest


width = front.width
VARIANTS = ("borrowed", "sealed")
CAPTURE = "49dcebec06f1fe281f6cc43c06efdfd887588ae1b028e5c45f28f40cb2bf3d54"
ROOT = "a403b841e75fc99c0ae99059806812106e19a4acd5d90a1d7ff1abe6fda13e45"
CASES = "8ca4e83b8df9013d7cc233e03884ff3159a63d7bc5b0dc7711aba2aa68ad1b74"


def expected(n, policy, arm):
    require(arm in VARIANTS, "different width arm")
    before = front.expected(n, policy, "borrowed")
    before["fold"]["overflow_fallback"] = False
    before["tables"].update(decreased=0, inserted=0, payment_probes=0)
    if arm == "borrowed":
        return before
    pair = 424 if n > 128 else 24+before["selection"]["cursor_extra"]
    body = 0 if n > 128 else 336
    selection, tables = before["selection"], before["tables"]
    before["guard"] = arm
    before["terminal"] = dict(active=1, closed=0, present=1, records_returned=0, ends=0,
                              bytes_returned=0, capacity_returned=0, pair_bytes=pair,
                              body_bytes=body, boxed=pair+body, boxed_slots=3*pair+body,
                              boxed_growth=3*pair+body,
                              with_slots=max(selection["extra_peak"], selection["capacity"]+
                                             tables["peak_capacity_bytes"]+3*pair+body),
                              with_tables=selection["occupied"]+tables["peak_bytes"]+pair+body)
    return before


def verify(trial, answer, model):
    changes = list(width.differences(trial, answer, model))
    require(not changes, changes[:4])
    for name in ("fold", "tables", "selection", "lookup", "rank_mask", "terminal"):
        require((name in answer) == (name in model), (trial, name))
        if name in model:
            require(canonical(answer[name]) == canonical(model[name]), (trial, name))
    require(("failure" in answer) != ("mass" in answer), ("missing verdict", trial))


def signature(root, expected_sum):
    hashes = {p.name: digest(p.read_bytes()) for p in root.iterdir()}
    require(digest(canonical(hashes)) == expected_sum, "changed raw transport")
    return len(hashes)


def widths(root, control, pack=None):
    jobs = list(product(width.WIDTHS, width.IMAGES, width.DIRECTIONS, VARIANTS))
    previous = width.load(control, product(width.WIDTHS, width.IMAGES, width.DIRECTIONS,
                                           front.VARIANTS))
    signatures = {Path(k).stem: digest(data) for k, data in previous.items()}
    require(digest(canonical(signatures)) == prior.CAPTURE, "different order control")
    panels = width.load(root, jobs)
    require({f"{n}.{image}.{policy}.{arm}.answer" for n, image, policy, arm in jobs} == set(panels),
            "wrong number of width observations")
    totals = Counter()
    signatures = {}
    for n, image, policy, arm in jobs:
        label = f"{n}.{image}.{policy}.{arm}"
        result = panels[label+".answer"]
        row = json.loads(result)
        verify(label, row, expected(n, policy, arm))
        signatures[label] = digest(result)
        if arm == "sealed":
            totals.update(terminal=row["terminal"]["ends"], mass=int(row["mass"]),
                          records=row["search"]["peak_records"], wide=int(row["rank_mask"]["wide"]))
            del row["terminal"]
            row["guard"] = "borrowed"
        baseline = previous[f"{n}.{image}.{policy}.borrowed.answer"]
        require(prior.costs(canonical(row)) == prior.costs(baseline), ("width drift", label))
    require(digest(canonical(signatures)) == CAPTURE, "invalid width digest")
    if root.is_dir():
        require(signature(root, ROOT) == 252, "width files")
    if pack:
        require(root.is_dir(), "pack a raw capture")
        with pack.open("xb") as output:
            output.write(width.encode(panels))
        require(width.load(pack, jobs) == panels, "lossy archive")
    return dict(trials=len(jobs), answers=CAPTURE, ties=len(jobs)//2, sealed=totals)


def read_cases(root, pack=None):
    if root.is_dir():
        records = {p.name: p.read_bytes() for p in root.iterdir()}
    else:
        payload = gzip.decompress(root.read_bytes())
        data = json.loads(payload)
        require(payload == canonical(data), "different representation")
        records = {k: b64decode(v, validate=True) for k, v in data.items()}
    pins = {name: digest(data) for name, data in records.items()}
    require(len(records) == 84 and digest(canonical(pins)) == CASES, "case file changed")
    if pack:
        require(root.is_dir(), "pack a raw capture")
        payload = canonical({key: b64encode(v).decode("ascii") for key, v in records.items()})
        output = BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=output, compresslevel=9, mtime=0) as stream:
            stream.write(payload)
        with pack.open("xb") as target:
            target.write(output.getvalue())
        require(read_cases(pack) == records, "lossy archive")
    return records


def boundaries(root, pack=None):
    records = read_cases(root, pack)
    report = Counter()
    for name, n, m, b, arm, cap in caps.jobs():
        request = caps.request(n, m, b, arm, cap)
        model = caps.price(n, m, b, cap, arm)
        for image in width.IMAGES:
            trial = f"{name}.{image}.{arm}.{cap}"
            require(canonical(json.loads(records[trial+".json"])) == canonical(request), trial)
            require(not records[trial+".stderr"], "worker diagnostic")
            row = json.loads(records[trial+".stdout"])
            verify(trial, row, model)
            report.update(trials=1, successes=int("mass" in row),
                          records=row["search"]["peak_records"],
                          refusals=int("failure" in row),
                          events=sum(row["search"]["events"]))
    return dict(report, files=CASES)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("control", type=Path)
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--pack-cases", type=Path)
    args = parser.parse_args()
    require(not args.pack_cases or args.cases, "specify cases before packing")
    report = dict(widths=widths(args.root, args.control, args.pack))
    if args.cases:
        report["boundaries"] = boundaries(args.cases, args.pack_cases)
    print(json.dumps(report, indent=2, sort_keys=True))
