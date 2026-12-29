"""Mutation tests need only panel extracts, never the graph or an engine."""

from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired as a
import rank
import sanitize
from evidence import DATA, LABELS, json_read, read_csv, stats


def verify(p, t):
    a.check_schedule(p, t)
    ps = a.groups(t["processes"], "slot", "phase")
    cs = a.groups(t["calls"], "slot", "phase")
    pages = a.groups(t["pages"], "slot")
    for r in t["runs"]:
        a.check_slot(r, p, ps, cs, pages)
    a.check_existing(t)
    return list(a.contrasts(p, t))


def mutate(source, table, key, value):
    t = deepcopy(source)
    t[table][0][key] = value
    return t


def panel(extract):
    p, t, _ = a.load(extract)
    baseline = verify(p, deepcopy(t))
    failures = [
        ("runs", "case", "0"),
        ("calls", "answer", "0"),
        ("calls", "trial", "1"),
        ("processes", "status", "timeout"),
        ("processes", "slot", "unknown"),
        ("processes", "max_rss_bytes", "42"),
        ("pages", "limit", "1"),
        ("pages", "ns", "0"),
        ("pages", "rows", "1"),
        ("pages", "index", "5"),
        ("runs", "pages_seven_ns", "0"),
        ("runs", "SPO_bytes", "1"),
        ("runs", "view_used", "1"),
        ("processes", "wall_ns", "2"),
        ("summary", "median_bytes", "43"),
        ("contrasts", "control_slot", "unknown"),
        ("contrasts", "bytes_per_triple_ratio", "0"),
    ]
    for table, key, value in failures:
        try:
            verify(p, mutate(t, table, key, value))
        except ValueError:
            pass
        else:
            raise RuntimeError(f"Accepted modified {table}/{key}")
    a.need(
        all(x["median_ratio"] is None for x in baseline if x["valid_ratios"] < x["n"]),
        "Unsupported zero denominator",
    )
    return len(failures)


def rejected(f, *args):
    try:
        f(*args)
    except ValueError:
        return 1
    raise RuntimeError(f"Accepted mutation in {f.__name__}")


def controls():
    root = DATA / "rank"
    rows = read_csv(root / "pages.csv")
    processes = read_csv(root / "processes.csv")
    plan = json_read(root / "plan.json")
    a.need(rank.check_schedule(processes) == ["1", "2", "3", "4"], "Trial count")
    p = next(r for r in processes if r["strategy"] == "pages-rank")
    pages = [r for r in rows if r["directory"] == p["directory"]]
    c = plan["cases"][p["case"]]
    rank.check_cost(p, pages, c)
    count = 0
    for field, bad in (
        ("requested_ids", "999"),
        ("accepted_spans", "4"),
        ("rows", "1"),
        ("index", "4"),
        ("offset", "77"),
        ("sha256", "0" * 64),
        ("batch_rows", "-1"),
    ):
        modified = deepcopy(pages)
        modified[0][field] = bad
        count += rejected(rank.check_cost, p, modified, c)
    for field in ("open_view_seven_ns", "wall_ns", "seven_pages_ns"):
        count += rejected(rank.check_cost, dict(p, **{field: "0"}), pages, c)
    count += rejected(rank.check_schedule, processes[:-1])
    quartets = read_csv(root / "matched.csv")
    quartets[0]["pages-rank_batch_rows"] = "0"
    return count + rejected(rank.matches, rows, quartets)


def privacy():
    samples = [
        ("directory", "files/entity"),
        ("slot", "unapproved"),
        ("arm", "tag"),
        ("error", "arbitrary text"),
        ("case", "=cmd"),
        ("sha256", "0" * 63),
        ("reason", "failure"),
    ]
    return sum(rejected(sanitize.safe, k, v) for k, v in samples)


def pairing():
    a.need(stats([1, 9, 2], [2, 10, 1])["median_ratio"] == 0.9, "Round identity lost")
    a.need(stats([1, 1, 1], [2, 0, 1])["median_ratio"] is None, "Invalid denominator")
    a.need(stats([1, 2, 3], [2, 2, 2], higher=True)["wins"] == 1, "Throughput direction")
    a.need(stats([1, 2, 3], [2, 2, 2])["ties"] == 1, "Tie accounting")


if __name__ == "__main__":
    mutations = sum(panel(DATA / label / "extract") for label in LABELS)
    pairing()
    print("Rejected", mutations + controls() + privacy(), "mutations")
