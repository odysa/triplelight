"""Check physical search counters against verified logical proof staircases."""

from collections import Counter
import gzip
from itertools import product
import json
from pathlib import Path
import sys

from .role_costs import require
from .role_prices import MODES, archive, cases, digest, packet, profiles, verify


POLICIES = ("Meeting", "Paired", "Early", "Forward", "Reverse")
SCHEDULE = tuple(product(POLICIES, MODES[:5]))


def predict(policy, certs, schedule=None):
    """No image, graph, timing or back-end counters are inputs to this computation."""
    require(policy in POLICIES, "unknown search order")
    x, y = Counter(), Counter()
    reverse_starts = set()
    meets = reused = 0
    for (s, t), c in sorted(certs.items()):
        a, b = c.points[-1][0], c.points[0][1]
        f0, r0 = x[s], y[t]
        open_f = policy != "Reverse"
        open_r = policy == "Reverse" or (policy != "Forward" and f0 < a)
        if policy == "Forward":
            reused += x[s] >= a
            x[s] = max(x[s], a)
        elif policy == "Reverse":
            reverse_starts.add(t)
            reused += y[t] >= b
            y[t] = max(y[t], b)
        elif x[s] >= a:
            reused += 1
        else:
            reverse_starts.add(t)
            d = min(max(0, i - x[s], j - y[t]) for i, j in c.points)
            x[s] += d
            y[t] += d
            reused += d == 0
            if policy == "Early" and d and x[s] >= a:
                y[t] -= 1
            if x[s] < a and y[t] < b:
                require(policy == "Meeting" and c.decided(x[s], y[t]), "undecided pair")
                meets += 1
        if schedule is not None:
            schedule.extend((int(open_f) + 2 * int(open_r), x[s] - f0, y[t] - r0))

    f, r = sum(x.values()), sum(y.values())
    starts = [0 if policy == "Reverse" else len({s for s, _ in certs}), len(reverse_starts)]
    return dict(events=[f, r], pairs=len(certs), rounds=max(f, r), reuse=reused,
                meetings=meets, starts=starts, diagonal="0")


def matrices(yago, joint):
    path = archive(yago, joint)
    data = json.loads(gzip.decompress(path.read_bytes()))
    prices = verify(data, yago=yago, joint=joint)
    name = "joint-prices.json" if joint else "prices.json"
    require(prices == json.loads(path.with_name(name).read_bytes()), "price mismatch")
    for key in cases(yago):
        q, checksum = packet(key, yago)
        modes = dict(profiles(data["graphs"][key]["events"], q))
        attempts = {}
        for policy, mode in SCHEDULE:
            rule = "literal" if policy == "Meeting" else "direct"
            fields = predict(policy, modes[mode][rule])
            metric = "paired" if policy == "Meeting" else policy.lower()
            value = prices["graphs"][key]["modes"][mode][rule][metric]
            require(sum(fields["events"]) == value, "policy replay disagrees")
            attempts[policy, mode] = fields
        yield key, q, checksum, attempts


def check(folder, arm, q, checksum, expected, *, schedule=SCHEDULE, positions=None, detail=None):
    """One pinned campaign. Budget refusals are separate from completed results."""
    plan = json.loads((folder / "plan.json").read_bytes())
    require(plan["schema"] == "fiber-campaign-v1" and plan["arm"] == "G-" + arm,
            "unexpected campaign")
    require(plan["pins"]["packet"]["sha256"] == checksum, "different demand packet")
    require(plan["jobs"] == [list(job) for job in schedule], "wrong schedule")
    require(plan["flags"]["star"] is False, "positive demand only")
    require(plan["flags"].get("positions") is positions, "wrong navigation")
    version = "fiber-reach-v1" if positions is None else "fiber-reach-v2"
    base = {key: q[key] for key in ("left", "right", "predicate")}
    verified, refused, counts = [], [], Counter()
    for i, (policy, projection) in enumerate(schedule):
        item = folder / str(i)
        job = json.loads((item / "request.json").read_bytes())
        require(job == dict(base, **plan["flags"], policy=policy, projection=projection),
                "different request")
        raw = (item / "stdout").read_bytes()
        row = json.loads(raw)
        resources = json.loads((item / "resources.json").read_bytes())
        verdict = json.loads((item / "verdict.json").read_bytes())
        require(resources["exit_code"] == 0 and resources["status"] == "ok", "run failed")
        require(row["schema"] == version and row["arm"] == arm + "-fibers",
                "wrong reader")
        require(row.get("positions") is positions, "actual navigation differs")
        require((row["policy"], row["projection"]) == (policy, projection), "wrong mode")
        require(row["search"]["peak_records"] <= job["records"], "record budget exceeded")
        if detail is not None:
            detail[policy, projection] = row
        if "failure" in row:
            require(row["failure"] == verdict == "query-Budget" and "mass" not in row,
                    "unrecognized refusal or partial answer")
            refused.append(i)
            continue
        require(verdict == "ok" and row["mass"] == str(q["positive"]), "wrong weight")
        fields = expected[policy, "Marks" if projection == "Stream" else projection]
        for k, v in fields.items():
            require(row["search"][k] == v, f"{folder.name} attempt {i}, counter {k}")
        counts["forward"] += fields["events"][0]
        counts["reverse"] += fields["events"][1]
        counts["meetings"] += fields["meetings"]
        counts["reused"] += fields["reuse"]
        verified.append([i, fields])
    proof = json.dumps(verified, sort_keys=True, separators=(",", ":")).encode()
    return dict(pins=plan["pins"], completed=len(verified), budget_slots=refused,
                checked_sha256=digest(proof), totals=dict(counts))


def audit(root):
    result = {}
    for arm in ("role", "joint"):
        for key, q, checksum, expected in matrices(False, arm == "joint"):
            label = "skew" if key == "10m-adaptive" else key.removeprefix("pilot-")
            name = f"{arm}-{label}"
            result[name] = check(root / name, arm, q, checksum, expected)
    return result


if __name__ == "__main__":
    receipts, = sys.argv[1:]
    print(json.dumps(audit(Path(receipts)), indent=2, sort_keys=True))
