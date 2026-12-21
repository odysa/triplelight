"""Compare linked, immediate and adaptive CRJ retirement on the same YAGO labels."""

import argparse
import gzip
import json
from pathlib import Path

from contact_demo import require
import contact_yago as study
import contact_yago_timing as timing

SOURCE = "038d5c59df40317ec46ff2033f2771e80a9a4e75"
TREE = "48f9704363d65d46b10e5b9ca50fd06e39397100"
ARMS = ("contact-retire", "contact-switch", "contact-forecast", "contact-rent")
PANEL = study.Panel((SOURCE, TREE), ARMS, frozenset())


def work(r):
    return (
        r["demand_sha256"],
        r["pairs"],
        r["rounds"],
        r["events"],
        r["edges"],
        r["contact_bulk"],
        r["contact_closed_rows"],
        r["contact_closed_columns"],
        r["contact_future_pairs"],
        r["contact_replaced_pairs"],
        r["contact_forward_pairs"],
        r["contact_negative_pairs"],
        r["peak_bytes"],
        r["contact_index_bytes"],
        r["contact_index_declined"],
    )


def decision(d, rows, columns):
    """Recompute the online choice from the published boundary counters."""
    plan = d["contact_policy"]
    state = d["rent_state"]
    axes = d["rent_axes"]
    visits, events = d["rent_calls"], d["rent_events"]
    row, upper, tail = d["rent_rows"], d["rent_upper"], d["rent_remaining"]
    request, refund = d["rent_request"], d["rent_refund"]
    if state == "prelude":
        require(
            d["pairs"] == 0
            and d["events"] == d["contact_events"]
            and (axes, visits, events, row, upper, tail, request, refund) == (0,) * 8,
            "work after prelude completion",
        )
        return "retire"
    require(axes == rows + columns, "wrong switching threshold")
    require(
        d["contact_events"] <= events <= d["events"]
        and 0 <= visits <= d["pairs"]
        and 0 <= row <= rows
        and 0 <= tail <= (rows - row) * d["contact_live_columns"],
        "invalid row boundary",
    )
    threshold = axes + events
    if plan == "forecast":
        require(
            (visits, events, row, request, refund) == (0, d["contact_events"], 0, 0, 0)
            and tail == rows * d["contact_live_columns"]
            and 0 <= upper <= tail
            and state == ("forecast" if upper > threshold else "small"),
            "wrong exposure forecast",
        )
        return "switch" if state == "forecast" else "retire"
    require(plan == "rent" and upper == 0, "unknown adaptive plan")
    require(visits <= threshold + columns, "row overshoot")
    predicted = (
        "retained"
        if visits <= threshold
        else "tail"
        if tail <= threshold
        else "upgrade"
        if refund
        else "denied"
    )
    require(predicted == state, "wrong adaptive decision")
    if state in ("upgrade", "denied"):
        require(0 < row < rows and tail % (rows - row) == 0, "nonrectangular suffix")
        live = tail // (rows - row)
        rounded = 1 << (live - 1).bit_length()
        require(request == 1280 + 44 * live + 8 * rounded, "wrong ranked roster charge")
        require(
            refund == (d["contact_index_bytes"] - 16 * rows if state == "upgrade" else 0),
            "bad ledger transfer",
        )
    else:
        require((request, refund) == (0, 0), "unexpected index charge")
    return None if state == "upgrade" else "retire"


def verify(data):
    result = study.verify(data, PANEL)
    verify_decisions(data)
    return result


def verify_decisions(data):
    controls = {}
    for row in data["rows"]:
        if row["status"] != "ok" or not row["factor_path"]:
            continue
        (d,) = row["dispatch_path"]
        (f,) = row["factor_path"]
        group = row["mode"], row["sweep"], row["name"], row["call"]
        policy = d["contact_policy"]
        if policy in ("retire", "switch"):
            require("rent_state" not in d, "unexpected adaptive receipt")
            controls[group, policy] = d
            continue
        rows, columns = sorted((f["sources"], f["targets"]), reverse=True)
        chosen = decision(d, rows, columns)
        if chosen is not None and (group, chosen) in controls:
            require(work(d) == work(controls[group, chosen]), "different work from chosen control")
        if chosen is None and (group, "retire") in controls:
            linked = controls[group, "retire"]
            require(d["pairs"] <= linked["pairs"], "extra suffix demands")


def archive(data, path):
    with path.open("xb") as f:
        f.write(
            gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0)
        )


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "time", "verify"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--inputs", type=Path)
    args = parser.parse_args()
    out = args.directory.resolve()
    ledger, times = out / "ledger.json.gz", out / "times.json.gz"
    if args.action in ("capture", "time"):
        require(args.release and args.inputs, "need worker and inputs")
        release, inputs = args.release.resolve(), args.inputs.resolve()
    if args.action == "capture":
        out.mkdir(mode=0o700)
        study.capture(release, inputs, out / "diagnostic", PANEL)
        data = study.packed(out / "diagnostic")
        print(verify(data))
        archive(data, ledger)
        return
    data = read(ledger)
    print(verify(data))
    if args.action == "time":
        timing.collect(release, inputs, out / "timing", data, PANEL)
        trial = study.packed(out / "timing")
        print(timing.verify(trial, data, PANEL))
        archive(trial, times)
    else:
        print(timing.verify(read(times), data, PANEL))


if __name__ == "__main__":
    main()
