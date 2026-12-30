"""Mutations bypassing file hashes and small integer checks of the sample geometry."""

from account import DETAIL, PAIR, check_builder, need, panel, tsv
from tables import check_panel


def refuses(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("mutation passed")


def run(frames, points, plan, reg, receipt, bill, records, paired, details):
    rejects = 0

    def reject(fn, *args):
        nonlocal rejects
        refuses(fn, *args)
        rejects += 1

    def change(table, header, index, **updates):
        lines = table.splitlines(keepends=True)
        cells = lines[index + 1].decode().strip().split("\t")
        for name, value in updates.items():
            cells[header.index(name)] = str(value)
        lines[index + 1] = tsv([cells])
        return b"".join(lines)

    reject(panel, frames, points, paired + b"extra\n", details)
    reject(panel, frames, points, paired, details.splitlines(keepends=True)[0])
    for values in (
        {"arm": "window"},
        {"op": "other"},
        {"calls": 0},
        {"hint_bytes": 1},
        {"4096": 0},
    ):
        reject(panel, frames, points, change(paired, PAIR, 0, **values), details)
    for values in ({"main": 0}, {"hint_header": 64}, {"row": 7}):
        reject(panel, frames, points, paired, change(details, DETAIL, 0, **values))
    inverse = next(i for i, r in enumerate(records) if r[3] == "I")
    reject(panel, frames, points, change(paired, PAIR, inverse * 4, calls=1), details)
    for key in ("read", "max_array_payload"):
        reject(check_builder, plan, reg, bill | {key: 0})
    for key in ("slots", "cold", "header", "offsets"):
        reject(check_builder, plan, reg, bill | {"space": bill["space"] | {key: 0}})
    for key in ("matches", "negative"):
        reject(
            check_panel,
            reg,
            receipt | {"status": receipt["status"] | {key: 0}},
            records,
        )

    for a in range(64):
        for d in (1, 2, 3, 63, 64, 65, 127, 128, 129, 513, 65537):
            c = 2 + (a + d) // 64 - a // 64
            slots = [t * (d - 1) // (c - 1) for t in range(c)]
            need(
                slots[0] == 0
                and slots[-1] == d - 1
                and all(0 <= z - x <= 64 for x, z in zip(slots, slots[1:])),
                "sample spacing",
            )
    return rejects
