"""Prespecified multiplicative interactions over matched query medians."""
from statistics import geometric_mean

from gap_plan import PANELS
from plan import MODES

# Each tuple is (neither, first, second, both). The first four cells
# measure the effect of switching execution on a fixed pair of layouts.
# Each direct arm uses the most direct reader supported on that layout.
CONTRASTS = {
    "sharing_by_reader_v5": ("control-decoded", "shared-decoded", "control-stream", "shared-lane"),
    "sharing_by_reader_v6": ("adaptive-decoded", "combined-decoded", "adaptive-words", "combined-words"),
    "coding_by_reader_local": ("control-decoded", "adaptive-decoded", "control-stream", "adaptive-words"),
    "coding_by_reader_shared": ("shared-decoded", "combined-decoded", "shared-lane", "combined-words"),
    "sharing_by_coding_decoded": ("control-decoded", "shared-decoded", "adaptive-decoded", "combined-decoded"),
    "sharing_by_coding_direct": ("control-stream", "shared-lane", "adaptive-words", "combined-words"),
    "local_by_donor_on_combined": ("combined-stream", "combined-local", "combined-shared", "combined-lane"),
}


def interaction(times, arms):
    """A ratio below one means the joint time is below the multiplicative prediction."""
    if any(name not in times for name in arms):
        return None
    neither, first, second, both = (times[name] for name in arms)
    return (both / first) / (second / neither)


def per_query(times):
    result = {key: interaction(times, arms) for key, arms in CONTRASTS.items()}
    lhs, rhs = (result[f"sharing_by_reader_{codec}"] for codec in ("v6", "v5"))
    result["three_way"] = lhs / rhs if None not in (lhs, rhs) else None
    return result


def summarize(pairs, evict):
    """Recover each contrast from the medians divided by the common main reference."""
    summary = {}
    queries, arms = PANELS["cross"]
    first = ("cold", "first_residual") if evict else ("uncontrolled",)
    for mode in MODES:
        for phase in (*first, "warm"):
            contrasts = {}
            for query in queries:
                ratios = {name: pairs.get(f"cross/{mode}/{phase}/main/{name}", {}).get(query)
                          for name in arms if name != "main"}
                values = per_query({name: cost for name, cost in ratios.items() if cost is not None})
                for key, value in values.items():
                    contrasts.setdefault(key, {})[query] = value
            for key, observations in contrasts.items():
                matched = [v for v in observations.values() if v is not None]
                summary[f"{mode}/{phase}/{key}"] = dict(
                    per_query=observations, matched=len(matched), above_one=sum(v > 1 for v in matched),
                    geometric_mean=geometric_mean(matched) if matched else None)
    return summary
