"""Side-by-side projected demand and live support work without timing claims."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import Struct

from .expanding_checks import _Observer
from .expanding_panel import _data
from .front_checks import check
from .front_join import solve
from .front_shapes import prices, settled
from .hot_join import solve as retain
from .hot_shapes import bookends
from .two_ends_shapes import hubs, mixed


def _digest(log):
    codec, digest = Struct("<BBBQQ"), sha256()
    for d, key, value, done in log:
        digest.update(codec.pack(d, done, value is None, key, value or 0))
    return digest.hexdigest()


def _profile(data, name, n, expected, opt, width, *, exact=None):
    graph, left, right = data
    size = len(left)+len(right)
    plans = (("retain", False, None), ("expire", False, None), ("useful", True, None),
             ("linear", True, size), ("room", True, 8*size), ("mixed", True, None))
    if exact is not None:
        plans = (("useful", True, None), ("limit", True, exact))
    track = None
    outcomes = {}
    for plan, price, budget in plans:
        watch = _Observer(graph)
        if plan == "retain":
            trial = retain(watch, left, right, width=width)
        else:
            trial = solve(watch, left, right, width=width, price=price, budget=budget,
                          suffix=plan == "mixed")
            check(trial, width, min(len(left), len(right)), budget)
        if track is None:
            track = watch.log
        if (watch.log != track or trial["count"] != expected or trial["paid"] != len(track)
                or opt is not None and not opt <= len(track) <= 2*opt):
            raise ArithmeticError(("inconsistent sequence", name, n, plan, trial))
        outcomes[plan] = trial
    if exact is not None and outcomes["limit"] != outcomes["useful"]:
        raise ArithmeticError("peak budget did not attain unrestricted trajectory")
    return dict(name=name, n=n, cells=len(left)*len(right), ranks=size, expected=expected,
                optimum=opt, width=width, ordered_sha256=_digest(track), arms=outcomes)


def delayed(n, *, late, wide=False):
    data = settled(n, late=late)
    events, opt = prices(n, late)
    if late:
        a = n//4
        calls, peak = 26*a+1, 2*n+4
        old_calls, old_peak = 7*a*a+22*a, max(peak, 3*a*a-2*a-1)
        old_d, expiry_d, old_price = 8*a*a-4*a+1, 7*a*a-4*a+1, (2*a-1)**2
    else:
        calls, peak = 3*n+1, 2*n+1
        old_calls, old_peak = calls, peak
        old_d, expiry_d, old_price = n*n, 0, (n-1)**2
    row = _profile(data, "late" if late else "square", n, len(data[1])**2, opt,
                   4 if late else 1, exact=peak if wide else None)
    row["formula"] = dict(calls=calls, peak=peak, events=events, unfiltered_interior=old_d,
                          expire_calls=old_calls, expire_peak=old_peak, expire_interior=expiry_d,
                          unfiltered_tail=old_price)
    trial = row["arms"]["useful"]
    if (trial["calls"] != calls or trial["peak_pairs"] != peak or trial["paid"] != events
            or trial.get("interior", 0) or trial["residual"]):
        raise ArithmeticError(("useful formula", row))
    if not wide:
        old, expire = row["arms"]["retain"], row["arms"]["expire"]
        if (old["calls"] != old_calls or old["interior"] != old_d or old["residual"] != old_price
                or expire["calls"] != old_calls or expire.get("interior", 0) != expiry_d
                or expire["peak_pairs"] != old_peak or expire["potential"] != old_d
                or expire["residual"] != old_price):
            raise ArithmeticError(("expiry formula", row))
    return row


def panel():
    root = Path(__file__).resolve().parents[3] / "results" / "crj-rectangle-proof"
    prior = json.loads((root / "expanding-panel.json").read_text())
    totals = {}
    for record in prior["trials"]:
        name, n = record["name"], record["n"]
        row = _profile(_data(name, n), name, n, record["count"], record["optimum"], 2)
        yield row
        for plan, trial in row["arms"].items():
            tally = totals.setdefault(plan, Counter())
            base = row["arms"]["retain"]["calls"]
            tally.update(fewer=trial["calls"] < base, more=trial["calls"] > base)
            tally.update({k: v for k, v in trial.items() if isinstance(v, int) and k != "count"})
    yield dict(panel_totals=totals)
    for n in (8, 12, 16, 24, 32, 64, 128, 256):
        for late in (False, True):
            yield delayed(n, late=late)
    for k in (2, 3, 6, 7):
        yield _profile(hubs(127, k), f"hubs{k}", 127, 127**2, 127*(k+5), 2)
    for dense in (False, True):
        yield _profile(mixed(127, dense=dense), "clustered" if dense else "sparse",
                       127, 127**2, None, 2)
    data = bookends(512)
    yield _profile(data, "bookends", 512, sum(data[1].values())*sum(data[2].values()), 8*512, 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wide", action="store_true")
    cases = (delayed(32768, late=late, wide=True) for late in (False, True))
    for row in (cases if parser.parse_args().wide else panel()):
        print(json.dumps(row, sort_keys=True))
