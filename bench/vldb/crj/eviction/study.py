"""Audit public bounded WDBench ledgers without loading private IDs or traces."""
from collections import Counter
import json

from .batches import RESULT, verify
from .cache_checks import MODES, SMALL, LARGE
from .segments import WIDTH, combine


def _records(root, name):
    return map(json.loads, (root / (name + ".jsonl")).read_bytes().splitlines())


def _partitioned_costs(root, name, slots, profiles):
    pieces = []
    costs = {}
    for line in _records(root, name):
        if "chunk" in line:
            pieces.append(line)
            continue
        header = line["capture"]
        key = header["id"], header["strategy"]
        if profiles[key] != header or key in costs or line.get("slots", header["capacity"]) != slots:
            raise ValueError("inconsistent segment provenance")
        for index, piece in enumerate(pieces):
            chunk = piece["chunk"]
            if (piece["strategy"] != key[1] or chunk["size"] != min(WIDTH, header["pairs"] - index * WIDTH)
                    or chunk["lower"] > chunk["upper"] or chunk["lower"] < 0
                    or not 0 <= chunk["credit"] <= (slots if index else 0)):
                raise ValueError("wrong segment dimensions")
        total = combine([p["chunk"] for p in pieces])
        if total != line["aggregate"] or total["pairs"] != header["pairs"]:
            raise ValueError("bad segmented total")
        costs[key] = total
        pieces.clear()
    if pieces:
        raise ValueError("unclaimed partition")
    return costs


def _prices(root):
    profiles = {}
    intervals = {}
    windows = Counter()
    for row in _records(root, "ranges"):
        header = row["capture"]
        key = header["id"], header["strategy"]
        profiles[key] = header
        intervals[key] = {}
        for capacity in row["ranges"]["capacities"]:
            intervals[key][capacity["slots"]] = capacity["whole"]
            for sample in capacity["windows"]:
                exact, estimate = sample["calendar"], sample["estimate"]
                if exact is None or exact == "limit":
                    windows["blocked" if exact is None else "limit"] += 1
                else:
                    windows["exact" if estimate["lower"] == estimate["upper"] else "gap"] += 1
    for slots in (448, 512):
        updates = _partitioned_costs(root, f"segments-{slots}", slots, profiles)
        expected = {k for k in profiles if slots == 448 or k[0] == "c2rpqs/143"}
        if updates.keys() != expected:
            raise ValueError("incomplete segmented bounds")
        for key, interval in updates.items():
            intervals[key][slots] = interval
    for prices in intervals.values():
        previous = None
        for h in sorted(prices):
            current = prices[h]
            if previous and (current is None or current["lower"] > previous["upper"]):
                raise ValueError("memory monotonicity violated")
            previous = current
    return profiles, intervals, windows


def _heights(root, profiles, prices):
    records = {}
    for line in _records(root, "height-cache"):
        key = line["query"], line["policy"]
        h, k, mode = line["h"], line["k"], line["mode"]
        signature = key, (k, h), mode
        if signature in records or line["profile_sha256"] != profiles[key]["profile_sha256"]:
            raise ValueError("height trial provenance")
        v, p = line["virtual"], line["physical"]
        approximate = prices[key][h]
        if v["refused"] != (v["served"] < profiles[key]["pairs"]):
            raise ValueError("inconsistent completion")
        m = 1 + 2 * h // (k + 1 - h)
        if (p["events"] > v["events"] or p["peak"] > k or v["peak"] > k
                or v["counters"] > h * (m + 2) + 2 or p["frontier"] > k + 1
                or (mode == "retain" and p["wider_answers"])):
            raise ValueError("bad load or memory charges")
        if approximate is not None:
            if v["refused"] or v["repairs"] + v["decrements"] > m * (m + 2) * approximate["upper"]:
                raise ValueError("feasible capacity promise contradicted")
        if not v["refused"]:
            lower = prices[key][k]
            if lower is None or p["events"] < lower["lower"]:
                raise ValueError("completion undercut a certified bound")
        records[signature] = line
    expected = {(key, budget, mode) for key in profiles for budget in (SMALL, LARGE)
                if budget != SMALL or key[0] != "c2rpqs/143" for mode in MODES}
    if records.keys() != expected:
        raise ValueError("missing height trials")
    return records


def summarize(root=RESULT):
    verify(root)
    profiles, prices, windows = _prices(root)
    outcomes = _heights(root, profiles, prices)
    summary = {}
    for k, h in (SMALL, LARGE):
        for method in ("paired", "meeting"):
            tally = Counter()
            for key in profiles:
                if key[1] != method or (k == SMALL[0] and key[0] == "c2rpqs/143"):
                    continue
                strict, wide = (outcomes[key, (k, h), mode] for mode in MODES)
                tally["batches"] += 1
                if strict["virtual"]["refused"] or wide["virtual"]["refused"]:
                    tally["refused"] += 1
                    continue
                tally["online_eager"] += strict["virtual"]["events"]
                a, b = strict["physical"]["events"], wide["physical"]["events"]
                tally["online_retain"] += a
                tally["online_bypass"] += b
                tally["bypass_loss" if b > a else "bypass_win" if b < a else "bypass_tie"] += 1
                if prices[key][h]:
                    tally["compared"] += 1
                    tally["offline_lower"] += prices[key][h]["lower"]
                    tally["offline_upper"] += prices[key][h]["upper"]
            summary[f"{method}-{k}-{h}"] = tally
    return dict(windows=windows, heights=summary)


if __name__ == "__main__":
    print(json.dumps(summarize(), indent=2, sort_keys=True))
