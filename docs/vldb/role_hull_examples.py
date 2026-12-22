"""Realize rank masks and changed cuts at consecutive arrivals of a Raw BFS."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import role_guard_cases as cases, role_live_hull as hull, role_mask_calls as pulses
from . import role_probe_book as books
from .role_costs import require


SHAPES = {
    "dense-max": (67, 58, 51, (0, 1, 57)),
    "clipped-max": (66, 66, 3, (0, 64, 65)),
    "changed-cut": (11, 9, 9, (0, 1, 2, 8)),
    "endpoint": (47, 37, 23, (0, 24, 36)),
    "forced": (11, 10, 2, (0, 1, 2, 9)),
}


def graph(n, m, y, offsets):
    """Delay the first target. Put the observed arrivals in the next list."""
    first = n-m
    source, private = 1000, 1
    keys = [100+2*i for i in range(n)]
    active = {first+i for i in offsets}
    rows = [(source, 0, private)]
    rows += [(source, 0, keys[i]) for i in range(first, n) if i not in active]
    rows += [(private, 0, keys[first]-1+d) for d in (0, y, 2*m-1)]
    rows += [(key, 1, key) for key in keys]
    rows.sort()
    packet = cases.packet(rows, [[source, 1]], [[v, 1] for v in keys])
    require(packet["distance"][0][0] == 0 and packet["distance"][0][-1] == 2,
            "failed to delay the first root")
    return rows, packet


def verify():
    dense = books.generate("dense")
    output = {}
    with TemporaryDirectory() as folder:
        root = Path(folder)
        binary = root/"observer"
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                        "-o", binary, "-"], input=pulses.instrument(), check=True)
        for name, shape in SHAPES.items():
            n, m, y, offsets = shape
            mask = sum(1 << i for i in offsets)
            rows, packet = graph(*shape)
            path = root/"rows.bin"
            cases.write(rows, path)
            lines = pulses.calls.guard.execute(binary, path, "role", packet)
            chosen, = [line for line in lines if line.startswith("Raw Forward 0 ")]
            sample = chosen.split(" |")[1].strip()
            matches = sum(count for a, b, v, _, _, live, count in pulses.outcomes(sample)
                          if (a, b, v, live) == (n, m, y, mask))
            require(matches >= 1, "intended lookup missing from raw traversal")
            rule = "clipped" if name == "clipped-max" else "dense"
            book = b"" if rule == "clipped" else dense
            previous = books.Book(rule, book).lookup(n, m, y)
            result = hull.validate(hull.Hull(book), n, m, y, mask)
            output[name] = dict(matches=matches, previous=previous.pivots,
                                rule=rule, price=result._asdict())
    return output


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True, indent=2))
