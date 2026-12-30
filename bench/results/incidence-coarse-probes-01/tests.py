"""Prove that in-memory perturbations fail even beyond file SHA checks."""

from bundle import schedule
from projection import FIELDS, parse, tsv


def refuses(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("bad projection accepted")


def reject_mutations(panel, raw, frames, public, check):
    lines = raw.decode("ascii").splitlines()
    cells = [line.split("\t") for line in lines]
    refuses(parse, tsv(cells[:-1]), panel, schedule.points)
    refuses(parse, tsv(cells + [cells[-1]]), panel, schedule.points)

    def alter(row, **values):
        data = row.copy()
        for name, value in values.items():
            data[FIELDS.index(name)] = str(value)
        changed = cells.copy()
        changed[cells.index(row)] = data
        refuses(parse, tsv(changed), panel, schedule.points)

    alter(cells[1], pread_calls=0)
    alter(cells[1], directory=1)
    alter(cells[1], **{"4096": 0})
    alter(cells[3], role="coarse")
    alter(next(r for r in cells if r[2] == "member_hole"), op="member_absent")
    alter(next(r for r in cells if r[2] == "cross_hit"), op="star_hit")
    target = next(r for r in cells if r[:4] == ["998", "2", "pso", "coarse"])
    alter(
        target,
        main=int(target[FIELDS.index("main")]) - 1,
        axes=int(target[FIELDS.index("axes")]) + 1,
    )

    for bad in ({"negative": 247}, {"matches": 1153, "failed": 1}):
        counts = public["status"]["counts"] | bad
        refuses(
            check, public | {"status": public["status"] | {"counts": counts}}, frames
        )
    for name in ("regions.tsv", "frames.tsv", "footprints.tsv"):
        refuses(check, public | {"hashes": public["hashes"] | {name: "0" * 64}}, frames)
