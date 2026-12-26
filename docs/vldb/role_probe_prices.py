"""Direct matched comparisons from the four pinned receipt trees."""

from collections import Counter
from fractions import Fraction
from itertools import combinations
import json
from pathlib import Path

from . import role_panels, role_probe_native as replay
from .role_costs import require

ROOT = Path(__file__).resolve().parents[2] / "bench/results"
PINS = {
    11: "aeade0b80646b1da357e6e318f6b9a734fb558ce703abac02741fc905673a674",
    16: "76da0fbf8450e87d7b31b0b929a87618981534557f24822519c93c676ebe9e14",
    17: "4fc0972004261ee788ea365f4837e771f4fa00b32466353cfaf691010e471beb",
    18: "5a386bf495668cf33ed398edbfe6162fad2e0e4aa9e7e896adc3e75373c3752b",
}


def observations():
    grid = replay.lookup.forecasts(replay.lookup.builds.PINS)
    archives = {}
    for version, sha in PINS.items():
        arms = (
            replay.lookup.ARMS
            if version == 11
            else replay.RELEASES[f"g{version + 7}"].arms
        )
        folder = ROOT / f"role-recovery-v{version}"
        contents = role_panels.load(
            folder, sha, {f"{a}/{n}" for a in arms for n in grid}
        )
        for arm in arms:
            archives[arm] = contents / arm
    for name, item in grid.items():
        for i, job in enumerate(replay.guard.JOBS):
            costs, setups = {}, set()
            for arm, archive in archives.items():
                data = json.loads((archive / name / str(i) / "stdout").read_bytes())
                require(
                    data["guard"] == arm
                    and [data["policy"], data["projection"]] == job,
                    "arm or job drift",
                )
                probes = data["lookup"]
                setups.add((probes["setup_comparisons"], probes["setup_moves"]))
                costs[arm] = (
                    probes["comparisons"] + probes["probes"],
                    data.get("decision_table", {}).get("logical_bytes", 0),
                )
            require(len(setups) == 1, "incompatible setup charge")
            yield item["family"], name, job, costs


def free_floor(costs):
    best = min(costs[name][0] for name in ("finger", "dynamic", "clipped"))
    require(
        best == min(n for n, b in costs.values() if b == 0),
        "free table lookup beats the control",
    )
    return best


def envelope(costs):
    """First price in comparisons per table byte making some table-free rule optimal."""
    floor = free_floor(costs)
    return max(
        (Fraction(floor - n, b) for n, b in costs.values() if n < floor),
        default=Fraction(),
    )


def profile(rows):
    arms = list(rows[0])
    pairs = {}
    for x, y in combinations(arms, 2):
        deltas = [r[x][0] - r[y][0] for r in rows]
        pairs[x + "-" + y] = dict(
            less=sum(v < 0 for v in deltas),
            equal=deltas.count(0),
            more=sum(v > 0 for v in deltas),
            net=sum(deltas),
            best=min(deltas),
            worst=max(deltas),
        )
    boundaries = Counter(envelope(r) for r in rows)
    threshold = max(boundaries)
    return dict(
        n=len(rows),
        pairs=pairs,
        table_free_optimal=boundaries[0],
        searches={arm: sum(row[arm][0] for row in rows) for arm in arms},
        largest_break_even=str(threshold),
        ties_at_largest=boundaries[threshold],
        minimum_comparisons=sum(min(c[0] for c in r.values()) for r in rows),
        minimum_without_table=sum(free_floor(r) for r in rows),
    )


def report():
    groups = {}
    for family, name, job, row in observations():
        require(row["dense"][0] == row["aligned"][0], "selective plans disagree")
        group = "skew" if name.endswith("-skew") else "remainder"
        for key in (family, family + "/" + job[0], family + "/" + group):
            groups.setdefault(key, []).append(row)
    require(
        len(groups["panels"]) == 1248 and len(groups["extras"]) == 960,
        "incomplete panels",
    )
    return {k: profile(rows) for k, rows in groups.items()}


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
