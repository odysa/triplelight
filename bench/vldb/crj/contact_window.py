"""Compare sorted factor keys and row-local cursor storage independently."""

import argparse
from pathlib import Path

from contact_admission import SOURCE, TREE, ledger
import contact_demo as demo
from contact_demo import require
import contact_rent_edges as degree
from contact_rent_yago import archive, read
import contact_yago as study
import contact_yago_timing as timing

ARMS = ("contact-retire", *demo.COMPACT, "contact-recover")
PANEL = study.Panel((SOURCE, TREE), ARMS, frozenset(ARMS))
PRIOR = ("ledger", "degrees", "retry")


def stream(d):
    """Include physical access, paid events, decisions and future credits."""
    return tuple(
        d[k]
        for k in (
            "sources",
            "targets",
            "rows",
            "demand_sha256",
            "pairs",
            "rounds",
            "events",
            "seeks",
            "frame_advances",
            "edges",
            "contact_live_columns",
            "contact_bulk",
            "contact_matched",
            "contact_probes",
            "contact_reserved",
            "contact_redeemed",
            "contact_unopened",
            "contact_reverse_pairs",
            "contact_negative_pairs",
            "contact_closed_columns",
            "contact_closed_rows",
            "contact_forward_pairs",
            "contact_replaced_pairs",
            "contact_future_pairs",
            "contact_index_bytes",
        )
    )


def previous(paths=PRIOR):
    old = {}
    for key in paths:
        data = read(degree.RESULTS / f"{key}.json.gz")
        for r in data["rows"]:
            if r["status"] == "ok" and r["plan"] == "contact-retire" and r["factor_path"]:
                label = r["name"], r["sweep"]
                signature = stream(r["dispatch_path"][0])
                require(old.setdefault(label, signature) == signature, "unstable published stream")
    return old


def accounting(d, factors):
    m, n = sorted((factors["sources"], factors["targets"]), reverse=True)
    policy = d["contact_policy"]
    sorted_keys = policy in ("compact", "sorted", "recover")
    initial = 2560 + (32 * (m + n) + 128 * n if sorted_keys else 256 * (m + n))
    require(d["factor_bytes"] == d["factor_request"] == initial, "wrong endpoint reservation")
    require(initial <= d["peak_bytes"] <= 128 << 20, "reservation beyond cap")
    if policy == "recover" and not d["history_limited"]:
        ledger(d, m, n)
    if policy in ("compact", "window", "recover"):
        live = bool(d["contact_index_bytes"]) and not d["contact_index_declined"]
        require(not d["window_declined"], "window silently declined")
        require(d["window_bytes"] == (8 * m if live else 0), "wrong opening storage")
        require(0 <= d["window_released"] <= d["peak_bytes"], "bad reclaimed charge")
        require(0 <= d["window_resumed"] <= m - d["contact_unopened"], "resumed an omitted root")
        if not live:
            require(d["window_released"] == d["window_resumed"] == 0, "unnecessary suspension")
    else:
        require("window_bytes" not in d, "unexpected reclamation")


def verify(data, native=None):
    previous_streams = previous()
    if native is None:
        outcomes = study.verify(data, PANEL)
    else:
        require("first" not in data["meta"], "wrong degree scope")
        outcomes = degree.verify_against(data, PANEL, native["meta"])
    for r in data["rows"]:
        if r["status"] != "ok" or not r["factor_path"]:
            continue
        (f,), (d,) = r["factor_path"], r["dispatch_path"]
        accounting(d, f)
        require(
            stream(d) == previous_streams.get((r["name"], r["sweep"])),
            "changed proof, payment or physical work from published 128/256 MiB control",
        )
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "degrees", "time", "verify"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--inputs", type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    native, more, samples = (root / f"{key}.json.gz" for key in ("ledger", "degrees", "times"))
    if args.action != "verify":
        require(args.release and args.inputs, "need build and inputs")
        release, inputs = args.release.resolve(), args.inputs.resolve()
    if args.action == "capture":
        root.mkdir(mode=0o700)
        study.capture(release, inputs, root / "diagnostic", PANEL)
        data = study.packed(root / "diagnostic")
        print(verify(data))
        archive(data, native)
        return
    diagnostic = read(native)
    print(verify(diagnostic))
    if args.action == "degrees":
        degree.capture(release, inputs, root / "extra", panel=PANEL, worker=diagnostic["meta"])
        data = study.packed(root / "extra")
        print(verify(data, diagnostic))
        archive(data, more)
        return
    if args.action == "time":
        timing.collect(release, inputs, root / "timing", diagnostic, PANEL)
        data = study.packed(root / "timing")
        print(timing.verify(data, diagnostic, PANEL))
        archive(data, samples)
        return
    print(verify(read(more), diagnostic))
    print(timing.verify(read(samples), diagnostic, PANEL))


if __name__ == "__main__":
    main()
