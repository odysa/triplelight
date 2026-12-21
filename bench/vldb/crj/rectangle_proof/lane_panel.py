"""Fixed weighted controls and four tariffs with the same traversal chronology."""
import argparse
from collections import Counter
import json
from pathlib import Path

from .expanding_checks import _Observer
from .expanding_panel import _data
from .front_panel import _digest
from .front_shapes import settled
from .hot_shapes import bookends
from .lane_checks import TARIFFS, check
from .lane_join import solve
from .lane_oracle import audit
from .two_ends_shapes import hubs, mixed


def _data_for(row):
    n, name = row["n"], row["name"]
    if name in ("late", "square"):
        return settled(n, late=name == "late")
    if name.startswith("hubs"):
        return hubs(n, int(name[4:]))
    if name in ("clustered", "sparse"):
        return mixed(n, dense=name == "clustered")
    if name == "bookends":
        return bookends(n)
    return _data(name, n)


def _prices(row, data, suffix, *, wide=False):
    graph, a, b = data
    settings = dict(width=row["width"], suffix=suffix)
    prev = row["arms"]["mixed" if suffix else "useful"]
    controls = {}
    track = None
    for mode in ("raw", "eager", "race"):
        observed = _Observer(graph)
        trial = solve(observed, a, b, mode=mode, **settings)
        if track is None:
            track = observed.log
        if (track != observed.log or trial["count"] != row["expected"]
                or trial["paid"] != prev["paid"] or trial["calls"] != prev["calls"]
                or trial["labels"] != prev["labels"] or trial["residual"] != prev["residual"]):
            raise ArithmeticError(("model changed schedule", mode, row["name"], trial))
        if mode != "raw":
            check(trial, settings["width"], min(len(a), len(b)))
            if (trial.get("offered", 0) > prev.get("emitted", 0)
                    or trial.get("unique_marks", 0) > prev.get("new_pairs", 0)):
                raise ArithmeticError("unfunded stamp")
        controls[mode] = trial
    if _digest(track) != row["ordered_sha256"]:
        raise ArithmeticError("chronology differs from expiry")
    tariffs = {}
    for write, probe in (TARIFFS[:1] if wide else TARIFFS):
        watcher = _Observer(graph)
        result = audit(watcher, a, b, tariff=(write, probe), verify=False, **settings)
        if (watcher.log != track or result["count"] != row["expected"]
                or result.get("ideal_raw", 0) != controls["raw"].get("raw_scans", 0)*probe
                or result.get("ideal_fifo", 0) != controls["eager"].get("stamp_scans", 0)*write):
            raise ArithmeticError("incorrect comparator")
        if write == probe == 1:
            if any(result.get(k) != v for k, v in controls["race"].items()):
                raise ArithmeticError("audit differs from ordinary control")
        f, r = result.get("stamp_scans", 0), result.get("raw_scans", 0)
        receipt = {k: result.get(k, 0) for k in (
            "ideal_raw", "ideal_fifo", "oracle", "partial", "ratio_tight", "strips", "saved",
            "clock", "stamp_scans", "raw_scans", "first_stops", "peak_marks", "unique_marks"
        )}
        receipt["price"] = f*write + r*probe
        tariffs[f"{write}/{probe}"] = receipt
    return dict(chronology=row["ordered_sha256"], suffix=suffix, count=row["expected"],
                previous_peak=prev.get("peak_pairs", 0), previous_emissions=prev.get("emitted", 0),
                previous_memberships=prev.get("memberships", 0), arms=controls, prices=tariffs)


def panel(wide):
    root = Path(__file__).resolve().parents[3] / "results" / "crj-rectangle-proof"
    filename = "front-wide.jsonl" if wide else "front-panel.jsonl"
    totals = {}
    for row in map(json.loads, (root / filename).read_text().splitlines()):
        if "panel_totals" in row:
            yield dict(totals=totals)
            continue
        data = _data_for(row)
        receipt = dict(name=row["name"], n=row["n"], cells=row["cells"], width=row["width"])
        for label in (("plain",) if wide else ("plain", "mixed")):
            trial = _prices(row, data, label == "mixed", wide=wide)
            receipt[label] = trial
            group = totals.setdefault(label, dict(arms={}, tariffs={}))
            for key, result in trial["arms"].items():
                total = group["arms"].setdefault(key, Counter())
                total.update({k: v for k, v in result.items() if isinstance(v, int) and k != "count"})
            for key, result in trial["prices"].items():
                total = group["tariffs"].setdefault(key, Counter())
                total.update(result)
                total.update(worse_raw=result["price"] > result["ideal_raw"],
                             worse_fifo=result["price"] > result["ideal_fifo"],
                             better_both=result["price"] < min(result["ideal_raw"], result["ideal_fifo"]))
        yield receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wide", action="store_true")
    for record in panel(parser.parse_args().wide):
        print(json.dumps(record, sort_keys=True))
