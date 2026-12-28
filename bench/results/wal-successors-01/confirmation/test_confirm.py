"""In-memory falsification controls for the matched three-arm replay."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import confirm as c


def require(ok):
    if not ok:
        raise AssertionError("unexpected result")


def reject(action, *args):
    try:
        action(*args)
    except ValueError:
        return
    raise AssertionError("missed mutation")


def inputs():
    p = c.e.strict_json(c.PLAN)
    c.check_plan(p)
    reject(c.check_plan, {**p, "measured": p["measured"][1:] + p["measured"][:1]})
    reject(c.check_plan, {**p, "qualification": ["ABO"]})
    for key, value in (("primary_wins_min", 10), ("unrelated_geomean_max", "2")):
        bad = deepcopy(p)
        bad["screening"][key] = value
        reject(c.check_plan, bad)
    refs = c.references()
    sessions = list(c.rows("sessions.tsv", c.e.SESSION))
    calls = list(c.rows("calls.tsv.gz", c.e.CALL))
    runs, records, counts = c.collect(sessions, calls, refs)
    require(len(refs) == 120 and len(runs) == 36 and len(records) == 36)
    require(sum(map(len, records.values())) == 12960)
    for a in "AOB":
        require(counts["qualification"][a] == dict(workers=1, bindings=80100, openings=30,
                                                    first=120, warm=240))
        require(counts["measured"][a] == dict(workers=12, bindings=961200, openings=360,
                                               first=1440, warm=2880))
    reject(c.collect, sessions[:-1], calls, refs)
    reject(c.collect, sessions, calls[:-1], refs)
    reject(c.collect, sessions, calls + [calls[0]], refs)
    swapped = sessions.copy()
    swapped[4], swapped[5] = swapped[5], swapped[4]
    reject(c.collect, swapped, calls, refs)
    for i, j, replacement in ((0, 0, "measured"), (360, 3, "B"), (1079, 14, "0"*64),
                              (1080, 1, "1"), (1080, 2, "1"), (1440, 3, "O"),
                              (1800, 4, "lower-64"), (1080, 5, "1"), (1081, 6, "1"),
                              (1080, 7, "1"), (1080, 8, "1"), (1080, 9, "full"),
                              (1080, 10, "0"), (1080, 11, "-1"), (1080, 12, "1"),
                              (1080, 13, calls[1081][13]), (1080, 14, calls[1081][14])):
        old = calls[i][j]
        require(old != replacement)
        calls[i][j] = replacement
        reject(c.collect, sessions, calls, refs)
        calls[i][j] = old
    calls[0][10] = "999999999"
    require(c.collect(sessions, calls, refs) == (runs, records, counts))
    return runs, records, counts


def matched(runs, records, counts):
    summary, table = c.analyze(runs, records, counts)
    require(len(table) == 2388)
    for warm in (False, True):
        ratios = {}
        for contrast in c.RATIOS:
            num, _, den = contrast
            ns = [[sum(x.ns for x in records[b, a] if bool(x.repetition) == warm)
                   for b in range(12)] for a in (num, den)]
            ratios[contrast] = [Fraction(n, d) for n, d in zip(*ns)]
            item = next(t for t in table if t["ratio"] == contrast and t["scope"] == "pool"
                        and t["name"] == "all" and t["endpoint"] == "query"
                        and t["period"] == ("warm" if warm else "first"))
            require(item["wins"] == sum(x < 1 for x in ratios[contrast]))
            require(item["call_wins"] + item["call_losses"] + item["call_ties"]
                    == (2880 if warm else 1440))
            require(item["n"] == (240 if warm else 120))
        for i in range(12):
            require(ratios["B/O"][i] * ratios["O/A"][i] == ratios["B/A"][i])
    for contrast in c.RATIOS:
        den, num = [1]*12, [2 if v.index(contrast[0]) < v.index(contrast[2]) else 3 for v in c.ORDER]
        split = c.paired_order(c.grouped.ratio_summary(den, num), den, num, contrast)
        require(abs(split["num_first_gm"]-2) < 1e-12 and abs(split["den_first_gm"]-3) < 1e-12)
        require(len(summary[contrast]["screen"]) == (2 if contrast == "O/A" else 6))


def thresholds():
    pairs = {key: [([20], [21])]*12 for key in
             (("shape", "pristine"), ("shape", "unrelated"), ("pool", "controls"), ("pool", "rest"))}
    pairs["pool", "main"] = [([2], [1])]*11 + [([1], [1])]
    require(all(all(c.screen(pairs, r).values()) for r in c.RATIOS))
    pairs["pool", "main"][0] = ([1], [1])
    pairs["shape", "pristine"][0] = ([20], [22])
    require(c.screen(pairs, "O/A") == {"pristine": False, "unrelated": True})
    require(not c.screen(pairs, "B/O")["primary_wins"])
    pairs["pool", "main"] = [([3], [2])]*12
    require(not c.screen(pairs, "B/A")["primary_median"])
    pairs["shape", "unrelated"][0] = ([20], [22])
    require(not c.screen(pairs, "O/A")["unrelated"])


if __name__ == "__main__":
    matched(*inputs())
    thresholds()
    print("Frozen inputs, qualification isolation, contrast directions and gates passed.")
