"""Forecast the two original panels at unseen budgets, without opening a graph."""
import argparse
import runpy
from hashlib import sha256
from pathlib import Path

MODEL = '05062f06ecda93133a4e00f101bd7f39d93844d777d044116e9ab15beb6af946'
BUDGETS = (162, 163, 164)
PANELS = ("active", "bypass")
POLICIES = ("OO", "FO")
TURNS = ("prior", "target", "repeat")
PROFILES = (64,80,96,112,124,128,136,144,148,152,154,*range(155,176),180,184,192,208,
            224,240,248,252,256,272,280,304,320,336,352,368,384)

def predicted(f, streams):
    calls = []
    details = []
    for budget in BUDGETS:
        for panel in PANELS:
            for policy in POLICIES:
                info = []
                counts = f["run"](budget, f["PANEL"][panel], policy, streams, "primary", info)
                for role in TURNS:
                    calls.append((budget, panel, policy, role, *counts[role]))
                details.extend((budget, panel, *row) for row in info)
    assert len(calls) == 36 and len(details) == 24
    assert len({row[:4] for row in calls}) == len(calls)
    for panel in PANELS:
        for budget in BUDGETS:
            delta = [x[5] for x in calls if x[0] == budget and x[1] == panel]
            if panel == "bypass":
                assert delta[:3] == delta[3:]
            else:
                assert delta[4] - delta[1] == {162:-1121,163:192,164:2134}[budget]
    return calls, details

def screening(f, streams):
    """All capacities screened when selecting the new experiment."""
    for n in PROFILES:
        vals, totals, repeat = [], [], []
        for panel in ("active", "prewarm"):
            o, x = (f["run"](n, f["PANEL"][panel], arm, streams, "primary", None)
                    for arm in POLICIES)
            a, b = o["target"][1], x["target"][1]
            vals.extend([a,b,b-a])
            totals.append(x["prior_target"][1] - o["prior_target"][1])
            repeat.append(x["repeat"][1] - o["repeat"][1])
        yield (n, f["capacity"](n), *vals, *totals, *repeat)

def forecast(source):
    if source.is_symlink() or sha256(source.read_bytes()).hexdigest() != MODEL:
        raise ValueError("wrong model")
    f = runpy.run_path(str(source))
    streams, _ = f["construct"]()
    calls, details = predicted(f, streams)
    table = f["table"]
    return {
        "counts.tsv": table(("mib","panel","arm","role") + f["METRICS"],calls),
        "transitions.tsv": table(("mib","panel","role","arm") + f["HANDOFF"],details),
        "screen.tsv": table(("mib","slots","active_OO","active_FO","active_delta",
                             "prewarm_OO","prewarm_FO","prewarm_delta",
                             "active_sum","prewarm_sum","active_repeat","prewarm_repeat"),
                            screening(f, streams))
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    if args.out:
        args.out.mkdir(mode=0o700)
    for n, raw in forecast(args.model).items():
        if args.out:
            with (args.out/n).open("xb") as fp:
                fp.write(raw)
        elif raw != (here/n).read_bytes():
            raise ValueError(f"forecast differs for {n}")
        print(n, sha256(raw).hexdigest())

if __name__ == "__main__":
    main()
