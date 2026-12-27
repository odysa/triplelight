"""Reconcile complete physical images and solve the two bounded cover problems."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
ROWS = 9_720_000
S = 1_200_000
N = 8
MASK = (1 << N) - 1
GLOBAL_WIRE = 32 + 48 * N + 4
GLOBAL_LIVE = 48 + 32 * N
BODY_SLOT = 16
WIDTHS = (50, 1, 12_000, 1, 1_200, 50, 1)
ARITIES = (1, 1, 1, 1, 1, 2, 2)
PAGES = {"Pages"}
UNIT = {"Unit", "Flat"}
PAIR = {"Joint", "JointFlat"}
SOLO = PAGES | UNIT | {"Single", "Strip"}
GROUPED = SOLO | PAIR | {"Group"}
SHARED = GROUPED | {"Fused", "Repair", "RepairFlat"}
POLICIES = {"pages": PAGES, "units": PAGES | UNIT | PAIR, "single": SOLO,
            "group": GROUPED, "fused": SHARED, "maximal": SHARED}
CASES = ("observed", "reordered")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unique(entries):
    result = dict(entries)
    check(len(entries) == len(result), "duplicate JSON key")
    return result


def document(name):
    return json.loads((ROOT / name).read_bytes(), object_pairs_hook=unique)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def physical(ancestry, case):
    root = ancestry["ranks"]
    check(root["rows"] == ROWS and root["terms"] == 3_697_111, "wrong rank space")
    check(root["lift_bytes"] == 16 + 2 * 16, "lift envelope")
    historical = ancestry["historical"]
    coverage = historical["coverage"]
    check(all(coverage[k] == ROWS for k in ("lines", "distinct", "exact_memberships"))
          and coverage["terms"] == root["terms"] and coverage["duplicates"] == 0
          and coverage["missing_ranks"] == 0, "historical membership census")
    dictionary = historical["dictionary_bytes"]
    check(dictionary == 14_585_454, "dictionary charge")
    common = dictionary + root["lift_bytes"]
    pairs = list(ancestry["ordered"])
    check(len(pairs) == N and sum(d["rows"] for d in pairs) == ROWS, "coverage")
    if case == "reordered":
        change = ancestry["rotation"]
        m = change["m"]
        check(m == change["changed_psos"] == 64 and change["lift_bytes"] == 16 + 8 * m,
              "permutation lift")
        common += change["lift_bytes"]
        delta = sum(change[s]["bytes"] - pairs[3][s]["bytes"] for s in ("pso", "pos"))
        check(delta == change["delta_bytes"], "permutation price")
        pairs[3] = {**pairs[3], "pso": change["pso"], "pos": change["pos"]}
    sizes, nrows = [], []
    for pair in pairs:
        n = pair["rows"]
        nrows.append(n)
        minimum = 16 + 16 * ((n + 255) // 256)
        check(0 < n <= 1 << 22 and all(pair[k]["bytes"] > minimum for k in ("pso", "pos")),
              "projection lacks a payload or exceeds the row budget")
        sizes.append(pair["pso"]["bytes"] + pair["pos"]["bytes"])
    check(nrows == [S] * 5 + [2 * S, 48_000, 1_272_000], "row distribution changed")
    return sizes, nrows, common


def profiles(rows):
    # Each accepted profile keeps subject ranks, distinct labels and optionally
    # one u32 class per subject. Role 7 failed the frequency check.
    price = 0
    for n, arity, width in zip(rows[:7], ARITIES, WIDTHS):
        price += 8 * (n // arity + n // width)
        if width > 1:
            price += 4 * (n // arity)
    return price


def dense_axis(span, code_bytes, keys):
    """Account for the offset header, plane, dictionary and prefix checkpoints."""
    words = (span + 63) // 64
    codes = 8 * keys + code_bytes * words
    return 12 + 12 + codes, codes + 4 * ((words + 3) // 4)


def shared_prices(options):
    # All successful class candidates here use exactly the same subject set
    # as the pair except the isolated role 6. Count multiplicity as two
    # different lane encodings can cover an identical mask.
    pivot = [v for v in options if v[0] in UNIT | PAIR | {"Repair", "RepairFlat"}]
    grouped = [v for v in options if v[0] in {"Group", "Single"} and v[1] != 64]
    # The on-disk family loses its separate origin and 28 bytes of framing.
    # In memory, the 184-byte family handle and one axis heap disappear.
    wire, heap = dense_axis(1_295_139, 1, 128)
    expected = sorted((p[1] | g[1], p[2] + g[2] - (28 + wire), p[3] + g[3] - (184 + heap))
                      for p in pivot for g in grouped)
    actual = sorted((v[1], v[2], v[3]) for v in options if v[0] == "Fused")
    check(actual == expected, "materialized pair and partition prices do not explain fusion")


def catalogue(options, sizes, rows, record):
    residual = []
    denied = 0
    for kind, mask, wire, loaded, credit, eligible in options:
        check(kind in SHARED and all(type(q) is int for q in (mask, wire, loaded, credit, eligible))
              and 0 < mask <= MASK and min(wire, loaded) > 0, "malformed candidate")
        k = mask.bit_count()
        check(credit == sum(s for i, s in enumerate(sizes) if mask & 1 << i),
              "wrong displacement credit")
        check((kind in SOLO and k == 1) or (kind in PAIR | {"Repair", "RepairFlat"} and k == 2)
              or (kind in {"Group", "Fused"} and k >= 2), "shape and coverage disagree")
        if kind == "Pages":
            check(wire == credit and loaded == credit + 4200 and eligible == 1, "residual price")
            residual.append(mask)
        else:
            check(eligible == int(max(wire, loaded) <= credit), "admission rule")
            denied += 1 - eligible
    check(sorted(residual) == [1 << i for i in range(N)], "incomplete fallbacks")
    check(len(options) == record["options"] and denied == record["rejected_by_price"], "price census")
    shared_prices(options)
    check(record["source_arrays"] == sum(sizes) + 16 * sum(rows), "reference capacity")
    check(record["profiles"] == profiles(rows), "profile capacity")
    check(0 <= record["candidate_capacity"] <= 96 << 20, "candidate capacity bound")
    return record["source_arrays"] + record["profiles"] + record["candidate_capacity"]


def optimum(options, policy):
    """Iterative reachability on covered masks, independent of the Rust planner."""
    costs = {0: (0, 0)}
    for have in range(MASK):
        if have not in costs:
            continue
        w, r = costs[have]
        for kind, mask, wire, live, _, ok in options:
            if not ok or kind not in POLICIES[policy] or mask & have:
                continue
            pair = w + wire, r + live + BODY_SLOT
            key = have | mask
            if key not in costs or pair < costs[key]:
                costs[key] = pair
    check(MASK in costs, "no complete cover")
    return costs[MASK]


def verify_selection(options, rows, policy, common, record):
    used = wire = loaded = 0
    tally = dict(family=0, residual=0, segments=0)
    masks = []
    for index in record["picks"]:
        check(type(index) is int and 0 <= index < len(options), "unavailable option")
        kind, mask, w, r, _, ok = options[index]
        check(ok and kind in POLICIES[policy] and not used & mask, "inadmissible or overlapping")
        used |= mask
        wire += w
        loaded += r + BODY_SLOT
        masks.append(mask)
        label = {"Pages": "residual", "Strip": "segments"}.get(kind, "family")
        tally[label] += sum(n for i, n in enumerate(rows) if mask & 1 << i)
    check(used == MASK and record["body_masks"] == masks and tally == record["by_kind"],
          "coverage mismatch")
    check((wire, loaded) == optimum(options, policy), "nonminimal selection")
    wire += GLOBAL_WIRE
    loaded += GLOBAL_LIVE
    check(record["wire"] == wire and record["resident"] == loaded, "global framing")
    check(record["with_dictionary_and_lifts"] == wire + common, "common charge")
    return wire, loaded, wire + common


def components(p, case, images, credits):
    part = p[case]
    core = p["core"]
    check(core["axis_bytes"] + core["map_bytes"] + 52 == p["original_core"], "core price")
    parent = S
    tier = 4
    for d, owner in zip(p["evidence"], [2, 4, 0, 5], strict=True):
        width = d["width"]
        check(d["owner"] == owner and width == WIDTHS[owner] and d["degree"] == ARITIES[owner]
              and parent % width == 0 and d["classes"] * width == S, "refinement")
        check(d["role_header"] == 16 and (d["branch_bytes"] == 0) == (width == parent),
              "equal partitions must reuse a stage")
        tier += d["branch_bytes"] + d["labels_bytes"] + d["ordinal_map_bytes"] + 16
        parent = width
    check(tier == p["tier_tail"], "tier payload")
    edits = 0 if case == "observed" else 12 + 64 * 8
    family = p["original_core"] + edits + tier + 24
    check(part["nest_patch"] == edits and part["family"] == family, "sharing arithmetic")
    check(p["fallback"] == credits[6] and p["runs"] == 300 and
          p["segment"] == 16 + dense_axis(1_296_099, 2, 373)[0] + 8 * p["runs"], "remaining owners")
    full = family + credits[6] + p["segment"] + GLOBAL_WIRE
    check(full == part["length"] == images["fused"]["wire"], "complete index")
    check(part["sha256"] == images["fused"]["sha256"] == images["maximal"]["sha256"],
          "short and complete images differ")


def protocols(calls):
    check(set(calls) == set(POLICIES) - {"maximal"}, "missing validation cases")
    for policy, r in calls.items():
        full = policy == "fused"
        check(r["local_calls"] == 4776 and r["tuple_probes"] == [619] * 6,
              "probe census")
        check(r["rows_checked"] == [ROWS if full else 1024] * 6, "order coverage")
        check(r["fixed_intersections"] == r["same_body"] + r["fallback"]
              == (5760 if full else 210), "intersection coverage")
        if full:
            check((r["fallback"], r["window_calls"]) == (1152, 24), "window coverage")
        else:
            check(r["window_calls"] in (0, 24), "window coverage")


def reconcile(lineage, prices, report, run):
    check(set(prices) == set(report["trials"]) == set(CASES), "scenario set")
    check(len(set(report["unit_cases"])) == 7, "native unit cases")
    result = {}
    for case in CASES:
        credits, rows, common = physical(lineage, case)
        trial = report["trials"][case]
        check(report["components"]["incumbent_split"] == lineage["ordered"][6]["pso"]["bytes"],
              "residual split")
        arms = trial["layouts"]
        check(set(arms) == set(POLICIES), "missing ablation")
        check(set(prices[case]) == set(trial["planning"]) == {"catalogue", "bounded"},
              "planner set")
        held = {k: catalogue(options, credits, rows, trial["planning"][k])
                for k, options in prices[case].items()}
        columns = {}
        for key, arm in arms.items():
            scope = "bounded" if key == "maximal" else "catalogue"
            columns[key] = verify_selection(prices[case][scope], rows, key, common, arm)
        check(columns["fused"] == columns["maximal"], "short-plan charge")
        components(report["components"], case, arms, credits)
        protocols(trial["checks"])
        result[case] = (columns, held)
    source = report["trials"]["observed"]
    check(run["profile"] == "observed" and run["unit_passes"] == 7 and run["rows"] == ROWS,
          "native run profile")
    check(run["replay_sha256"] == source["transcript_sha256"] and
          run["compiler_sha256"] == lineage["original_toolchain"]["compiler_record_sha256"] and
          run["zstd_sha256"] == lineage["original_toolchain"]["zstd_archive_sha256"],
          "native transcript or toolchain")
    expected = {k: {field: v[field] for field in ("sha256", "wire")}
                for k, v in source["layouts"].items()}
    check(run["images"] == expected, "native payload digests")
    return result


def records():
    return [document(name + ".json") for name in ("lineage", "candidates", "ledger", "readback")]


def main():
    lineage, prices, report, run = records()
    native = {p.name: sha(p.read_bytes()) for p in (ROOT / "src").glob("*.rs")}
    check(native == lineage["native_sources"], "source digest mismatch")
    for case, (columns, held) in reconcile(lineage, prices, report, run).items():
        print(case)
        print("layout           wire         loaded     with dictionary and lift")
        for key in POLICIES:
            print(f"{key:<10} " + " ".join(f"{n:14,d}" for n in columns[key]))
        print("planner vectors  ", held)
        for i, metric in ((0, "index"), (2, "combined")):
            ref, new = columns["pages"][i], columns["fused"][i]
            print(f"{metric} saving   {ref-new:,} bytes ({100*(ref-new)/ref:.2f}%)")
    print("observed generator RSS bytes", run["generator_peak_rss_bytes"])
    print("observed native process RSS bytes", run["native_peak_rss_bytes"])


if __name__ == "__main__":
    main()
