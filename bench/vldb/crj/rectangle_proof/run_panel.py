"""Replay fixed controls and verify exact counters on two ordered families."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
from struct import Struct

from .expanding_checks import _Observer
from .front_panel import _digest
from .lane_panel import _data_for
from .run_checks import check
from .run_join import solve
from .run_shapes import calls, padded, prices


def _panel_trial(row):
    graph, left, right = _data_for(row)
    plans = {"fixed": dict(compressed=False), "scan": dict(jump=False),
             "race": {}, "eager": dict(mode="eager"), "mixed": dict(suffix=True)}
    results, width = {}, row["width"]
    old = row["plain"]["arms"]["race"]
    for label, opts in plans.items():
        watch = _Observer(graph)
        trial = solve(watch, left, right, width=width, **opts)
        check(trial, width, min(len(left), len(right)), label != "fixed", jump=label != "scan")
        if (_digest(watch.log) != row["plain"]["chronology"] or trial["count"] != old["count"]
                or trial["paid"] != old["paid"]):
            raise ArithmeticError(("changed schedule", row["name"], label))
        results[label] = trial
    if (results["fixed"]["calls"] > old["calls"] or results["fixed"]["labels"] != old["labels"]
            or results["race"]["calls"] > results["scan"]["calls"]
            or any(results["scan"].get(k) != results["race"].get(k)
                   for k in ("stamp_scans", "raw_scans", "clock", "labels"))):
        raise ArithmeticError("jump changed priced work")
    return results


def panel():
    root = Path(__file__).resolve().parents[3]/"results"/"crj-rectangle-proof"
    totals, emitted = {}, False
    for row in map(json.loads, (root/"lane-panel.jsonl").read_text().splitlines()):
        if "totals" in row:
            yield dict(totals=totals)
            emitted = True
            continue
        result = _panel_trial(row)
        prior = row["plain"]["arms"]["race"]["calls"]
        if not emitted:
            for label, trial in result.items():
                base = row["mixed"]["arms"]["race"]["calls"] if label == "mixed" else prior
                total = totals.setdefault(label, Counter())
                total.update(fewer=trial["calls"] < base, more=trial["calls"] > base)
                total.update({k: v for k, v in trial.items() if type(v) is int and k != "count"})
        yield dict(name=row["name"], n=row["n"], cells=row["cells"], width=row["width"],
                   prior=prior, ordered_sha256=row["plain"]["chronology"], arms=result)


def expected(n, k, striped):
    """Every individual event, generated arithmetically without following graph edges."""
    incoming = iter(range(k, k+(k+1)*n))
    outgoing = iter(range(k+(k+1)*n, k+(k+3)*n))
    x, y, s, t = (k+(k+i)*n for i in (3, 4, 5, 6))
    for i in range(n):
        yield 0, s+i, x+i, False
        yield 1, t+i, y+i, False
    rev = chain([None, k-1, None], incoming)
    fwd_end = True
    for i in range(n):
        for v in (None, *range(k)):
            yield 0, s+i, v, False
            yield 1, t, next(rev), False
        if i:
            for u in (None, k-1-(i % k if striped else i*k//n)):
                yield 0, s, None if fwd_end else next(outgoing), False
                fwd_end = False
                yield 1, t+i, u, False


class Ordered:
    """Reject the first chronology disagreement without materializing the trace."""
    def __init__(self, graph, stream):
        self.graph, self.known = graph, graph.known
        self.order = stream
        self.codec = Struct("<BBBQQ")
        self.hash = sha256()

    def stream(self, side, root):
        for term, done in self.graph.stream(side, root):
            if next(self.order, None) != (side, root, term, done):
                raise ArithmeticError("event chronology differs from formula")
            self.hash.update(self.codec.pack(side, done, term is None, root, term or 0))
            yield term, done

    def digest(self):
        if next(self.order, None) is not None:
            raise ArithmeticError("incomplete arithmetic sequence")
        return self.hash.hexdigest()


def delayed(n, k, striped, *, wide=False):
    graph, left, right = padded(n, k, striped=striped)
    formula = calls(n, k, striped)
    events, optimum = prices(n, k)
    plans = {"jump": {}} if wide else {"jump": {}, "point": dict(jump=False),
                                       "suffix": dict(suffix=True)}
    results = {}
    for label, opts in plans.items():
        watch = Ordered(graph, expected(n, k, striped))
        trial = solve(watch, left, right, width=k-1, guard=(0, 1), **opts)
        check(trial, k-1, n, True, jump=label != "point")
        if (trial["count"] != n*n or trial["paid"] != events or trial.get("raw_scans")
                or trial["calls"] != formula["point" if label == "point" else "jump"]
                or trial["labels"] != list(reversed(range(1, k)))
                or any(trial[key] != formula["releases"] for key in
                       ("residual", "potential", "intervals", "stamp_scans"))):
            raise ArithmeticError(("bad run formula", formula, trial))
        results[label] = trial
        digest = watch.digest()
    return dict(n=n, k=k, striped=striped, cells=n*n, formula=formula, ordered_sha256=digest,
                optimum=optimum, events=events, arms=results)


def controls(wide):
    for n in ((32768,) if wide else (127, 384, 1200)):
        for k in (3, 7):
            for striped in ((False,) if wide else (False, True)):
                yield delayed(n, k, striped, wide=wide)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    choices = parser.add_mutually_exclusive_group()
    choices.add_argument("--padded", action="store_true")
    choices.add_argument("--wide", action="store_true")
    args = parser.parse_args()
    records = controls(args.wide) if args.padded or args.wide else panel()
    for record in records:
        print(json.dumps(record, sort_keys=True), flush=True)
