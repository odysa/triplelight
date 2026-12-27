"""Reconcile the public Jena grade projection without opening a graph or answer body."""
from collections import Counter
from pathlib import Path
import argparse

HERE = Path(__file__).resolve().parent
ORDER = (234, 129, 133, 125, 126, 143, 124, 132, 127, 123)
REFERENCE_ROWS = (9, 189, 234, 209, 21220, 709993, 0, 198, 10, 13)
TIMEOUTS = {129, 133, 125, 143, 132}
HEADER = "case role reference_rows mapped projected tables loaded_edges retained_edges".split()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(value):
    need(value.isascii() and value.isdecimal() and str(int(value)) == value, "integer format")
    return int(value)


def check(data):
    lines = data.decode("ascii").splitlines()
    need(len(lines) == 11 and data == ("\n".join(lines) + "\n").encode(), "record count or framing")
    need(lines[0].split("\t") == HEADER, "unexpected fields")
    result = []
    anchored = set()
    for line, case, count in zip(lines[1:], ORDER, REFERENCE_ROWS, strict=True):
        fields = line.split("\t")
        need(len(fields) == len(HEADER), "column count")
        key, role, n, direct, reduced, tables, loaded, retained = fields
        need(key == f"c2rpqs/{case}" and number(n) == count, "case order or reference length")
        if case == ORDER[0]:
            need((role, direct, reduced) == ("control", "pass", "pass"), "control")
        else:
            expected = "incomplete/timeout" if case in TIMEOUTS else "match"
            need((role, direct, reduced) == ("target", expected, "match"), "changed target verdict")
        tables, loaded, retained = map(number, (tables, loaded, retained))
        need(0 < retained <= loaded <= 24_000_000, "graph bounds")
        if case == 143:
            need((tables, loaded) == (2, 8_531_447 + 3_127_958), "two-table graph")
        elif case == 234:
            need(tables == 3, "control graph")
            anchored.add(loaded - 18_675 - 3_127_958)
        else:
            base = 3_082_525 + 3_092_764 + 3_901_672
            if case == 133:
                need((tables, loaded) == (3, base), "three-table graph")
            else:
                need(tables == 4, "four-table graph")
                anchored.add(loaded - base)
        result.append((case, role, count, direct, reduced, loaded, retained))
    need(anchored == {2_971_018}, "shared anchored table")
    return result


def render(rows):
    control, *targets = rows
    summary = [
        "| Graph view | Control /234 | Targets | Match | Timeout | Disagreement |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for name, index in (("Full mapped HDT", 3), ("Query projection", 4)):
        statuses = Counter(row[index] for row in targets)
        summary.append(f"| {name} | {control[index]} | {len(targets)} | {statuses['match']} | "
                       f"{statuses['incomplete/timeout']} | {statuses['disagreement']} |")
    summary += [
        "",
        "| Case | Role | Reference rows | Mapped | Projected | Edges loaded | Edges retained |",
        "|---|---|---:|---|---|---:|---:|",
    ]
    for case, role, n, direct, reduced, loaded, retained in rows:
        mapped = "timeout" if direct == "incomplete/timeout" else direct
        summary.append(f"| /{case} | {role} | {n:,} | {mapped} | {reduced} | {loaded:,} | {retained:,} |")
    return "\n".join(summary) + "\n"


def verify(data, readme):
    table = render(check(data))
    need(readme.count(table) == 1, "stale or duplicated coverage tables")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--table", action="store_true", help="print both Markdown tables")
    data = (HERE / "coverage.tsv").read_bytes()
    if cli.parse_args().table:
        print(render(check(data)), end="")
    else:
        verify(data, (HERE / "README.md").read_text(encoding="utf8"))
        print("Checked 1 control and 9 targets per graph view. The five mapped timeouts remain incomplete.")
