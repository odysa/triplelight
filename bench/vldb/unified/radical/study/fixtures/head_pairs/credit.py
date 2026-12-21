"""Separate service-credit study over the frozen primary F requests."""

import argparse
import json
from pathlib import Path

import audit
import campaign


SCHEDULES = ("credit", "sliced")
MAX_ATOM = 3168
PRIMARY = "64fab9500f832d57762955d511cfdfacdd0d7919"


def work(r):
    return r["left"]["expansion"] + r["right"]["expansion"]


def measure(policy, row):
    m = row["meter"]
    slice_mode = policy == "sliced"
    if m["sliced"] != int(slice_mode):
        raise ValueError("unexpected granularity")
    spent = work(row)
    residual = 0
    allowance = 0
    for side in ("left", "right"):
        axis, units = row[side], row[f"{side}_units"]
        if (
            axis["expansion"] != m["service"] + units["residual"]
            or units["residual"] > units["allowance"]
            or not units["largest"] <= units["allowance"] <= axis["expansion"]
            or units["allowance"] > units["largest"] * axis["classes"]
            or units["count"] < axis["expanded"]
            or not 0 <= axis["expanded"] - units["completed"] <= axis["classes"]
        ):
            raise ValueError("invalid paid service ledger")
        if slice_mode:
            if units["largest"] > MAX_ATOM:
                raise ValueError("step bound violated")
        elif units["count"] != units["completed"]:
            raise ValueError("whole-head ledger reports a partial step")
        residual += units["residual"]
        allowance += units["allowance"]
    if spent != 2 * m["service"] + residual:
        raise ValueError("unpaid expansion bytes")
    return dict(paid=spent, lower=m["service"], residual=residual, allowance=allowance)


def compare(previous, new):
    if any(
        previous[key] != new[key]
        for key in ("name", "packet", "source", "image", "bytes")
    ):
        raise ValueError("different input or layout")
    ref = previous["cases"]
    fixed = {s: work(ref[f"{s}_cache"]["counters"]) for s in audit.SCHEDULES}
    best = min(fixed.values())
    prior = ref["forward_product"]["counters"]
    out = dict(name=new["name"], fixed=fixed, seed=prior["work"]["reads"] - work(prior))
    for schedule in SCHEDULES:
        a, b = (
            new["cases"][f"{schedule}_{kind}"]["counters"]
            for kind in ("cache", "product")
        )
        charged = measure(schedule, a)
        if (
            charged != measure(schedule, b)
            or any(a[k] != b[k] for k in ("meter", "left_units", "right_units"))
            or prior["open"] != a["open"]
            or a["work"]["reads"] - work(a) != out["seed"]
            or [r[:4] for r in prior.get("rectangle", [])]
            != [r[:4] for r in b.get("rectangle", [])]
            or prior["proof"]["ids"] != b["proof"]["ids"]
        ):
            raise ValueError("setup, trace or occurrence mismatch")
        for side in ("left", "right"):
            if any(
                prior[side][k] != b[side][k]
                for k in ("distinct", "classes", "seeded", "signatures")
            ):
                raise ValueError("grouping mismatch")
        # A complete head is one feasible sequence of slices. The
        # reverse reduction would discard possible intermediate wins.
        best = min(best, charged["paid"])
        if charged["lower"] > best:
            raise ValueError("constructive upper below certified lower")
        charged["upper"] = best
        out[schedule] = charged
    return out


def read_meta(path):
    with path.open() as stream:
        return json.loads(next(stream))


def check(args):
    if read_meta(args.primary)["revision"] != PRIMARY:
        raise ValueError("wrong primary revision")
    initial = campaign.verify(args.primary)
    before = audit.digest(args.primary)
    if args.exe:
        extra = dict(
            primary=before,
            path=audit.digest(Path(__file__)),
            ceiling=MAX_ATOM,
        )
        campaign.run(args, SCHEDULES, extra)
    after = read_meta(args.out)["supplemental"]
    if after["primary"] != before or after["ceiling"] != MAX_ATOM:
        raise ValueError("changed registration")
    later = campaign.verify(args.out, None if args.exe else args.sources, SCHEDULES)
    return [compare(a, b) for a, b in zip(initial, later, strict=True)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("primary", type=Path)
    for k in ("exe", "oracle", "image", "packets", "sources"):
        p.add_argument("--" + k, type=Path)
    args = p.parse_args()
    if args.exe and not all((args.oracle, args.image, args.packets, args.sources)):
        p.error("missing primary inputs")
    for row in check(args):
        print(json.dumps(row, separators=(",", ":")))


if __name__ == "__main__":
    main()
