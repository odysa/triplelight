"""Recompute the placement arithmetic and a zero-call lower bound from a read-only POS audit."""

SCENARIOS = {
    "unpriced": (0, 0),
    "light": (100, 256),
    "heavy": (1000, 64),
    "highcall": (1000, 256),
    "light_transfer": (100, 0),
    "transfer": (1000, 0),
}
FIELDS = {"stored", "primary", "extents", "references", "donor", "requests", "score"}
BUDGET = 256 << 20
CAP = 256 << 10
MAX = 6171


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def capacity(rows, predicates):
    blocks = (rows + 255) // 256
    buckets = predicates * 16384
    overhead = 655360
    compact = 16 * blocks + buckets + overhead
    old = 104 * blocks + buckets + overhead
    return dict(blocks=blocks, slots=16 * blocks, predicates=predicates,
                legacy=old, legacy_psodir=76 * blocks, compact=compact, budget=BUDGET,
                compact_admit=compact <= BUDGET, legacy_admit=old <= BUDGET)


def bound(selected, transfer, independent, q, call):
    """Any optimal set has an equal or better representative in [selected, transfer]."""
    require(selected["references"] <= transfer["references"] and
            selected["stored"] >= transfer["stored"] and
            selected["primary"] >= transfer["primary"] and
            selected["requests"] <= transfer["requests"] and
            selected["donor"] <= transfer["donor"] and
            selected["extents"] >= transfer["extents"], "inconsistent price nesting")
    reads = selected["extents"] - transfer["extents"]
    upper = selected["score"]
    lower = upper - q * call * reads
    require(lower >= 0, "invalid lower bound")
    require(reads * (CAP - MAX + 1) <= selected["stored"], "disjoint overflow bound")
    scale = (1000 + q) * (CAP - MAX + 1)
    require(scale * upper <= (scale + q * call) * lower, "relative bound")
    return dict(optional=transfer["references"] - selected["references"],
                read_gap=reads, lower=lower, upper=upper,
                fallback_lower=min(lower, independent["score"]),
                fallback_upper=min(upper, independent["score"]))


def policy(costs, q, call):
    base, scatter, ordered = [costs[k] for k in ("independent", "scatter", "ordered")]
    for arm in (base, scatter, ordered):
        require(arm.keys() == FIELDS and all(type(x) is int and x >= 0 for x in arm.values()),
                "bad cost fields")
        calls = arm["requests"] + arm["extents"]
        require(arm["score"] == 1000 * arm["stored"] + q * (
                arm["primary"] + arm["donor"] + call * calls), "invalid price")
        require(arm["stored"] <= arm["primary"] <= 256 * arm["stored"]
                and arm["references"] <= arm["requests"] <= 256 * arm["references"]
                and 27 * arm["requests"] <= arm["donor"] <= (2 * MAX) * arm["requests"],
                "invalid read accounting")
    require(all(base[k] == 0 for k in ("references", "requests", "donor")),
            "shared independent control")
    require(all(ordered[k] == scatter[k] for k in FIELDS - {"extents", "score"})
            and ordered["extents"] <= min(scatter["extents"], base["extents"]),
            "invalid scatter comparison")
    for k in ("primary", "stored", "score"):
        require(ordered[k] <= base[k], "ordered domination failed")
    require((ordered["score"] < base["score"]) == bool(ordered["references"]),
            "ordered strictness failed")


def parse(text, snapshot):
    lines = iter(text.splitlines())

    def read(label):
        fields = next(lines, "").split()
        require(fields and fields[0] == label, "missing " + label)
        values = {}
        for part in fields[1:]:
            name, value = part.split("=")
            require(name not in values, "duplicate metric")
            values[name] = int(value) if value.isdecimal() else value
        return values

    work = read("pos_stream")
    rows = snapshot["rows"]
    summary = capacity(rows, work["predicates"])
    blocks = summary["blocks"]
    require(work["decision"] == "admit" and work["stage"] == work["spills"] == 0
            and work["blocks"] == blocks and work["rows"] == rows
            and work["fixed"] == summary["compact"] <= work["budget"] == BUDGET
            and 0 <= work["pso_decoded"] <= snapshot["files_bytes"]["pso"] - 56 - 36 * blocks
            and 0 <= work["predicates"] <= rows, "incorrect workspace")
    costs = {}
    for name, (q, call) in SCENARIOS.items():
        decision = read("pos_price")
        require(decision["scenario"] == name, "changed scenario")
        arms = {}
        for arm in ("independent", "scatter", "ordered"):
            fields = read("pos_cost")
            require(fields.pop("arm") == arm, "wrong arm")
            arms[arm] = fields
        policy(arms, q, call)
        for arm in ("ordered", "scatter"):
            accepted = name == "unpriced" or arms[arm]["score"] < arms["independent"]["score"]
            require(decision[arm] == str(accepted).lower(), "incorrect veto")
        costs[name] = arms

    placed = read("pos_placement")
    checked = read("pos_verified")
    require(next(lines, None) is None, "unexpected audit output")
    local, shared = (costs["unpriced"][x] for x in ("independent", "ordered"))
    require(checked["rows"] == rows and checked["blocks"] == blocks
            and checked["references"] == shared["references"] <= blocks
            and 27 * checked["references"] <= checked["donor"] <= shared["donor"]
            and checked["payload"] == placed["local"] == local["stored"]
            and 56 + 36 * blocks + local["stored"] == snapshot["files_bytes"]["pos"]
            and 0 <= placed["partial_peak"] <= 2 * summary["predicates"]
            and placed["payload"] == shared["stored"], "incomplete replay")
    bounds = {}
    for name, (q, call) in SCENARIOS.items():
        hi = {0: "unpriced", 100: "light_transfer", 1000: "transfer"}[q]
        base = costs[name]["independent"]
        require(all(base[k] == local[k] for k in FIELDS - {"score"}), "changed baseline")
        bounds[name] = {arm: bound(costs[name][arm], costs[hi][arm], base, q, call)
                        for arm in ("ordered", "scatter")}
    return dict(capacity=summary, work=work, placement=placed, checked=checked,
                costs=costs, certificates=bounds)
