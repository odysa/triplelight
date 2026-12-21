"""Derive Meeting admission limits from the sealed G12 panel and two prior oracles."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from cut_panel import SEEDS, grid
from docs.vldb import role_reuse, role_seed, role_support
from docs.vldb.role_costs import require
from docs.vldb.role_prices import digest

PIN = "236c6b2365dfcae97e8b53294b568a9a941ebc3d72461376f9eefe56de5d2c29"


def prices(fixture, support, reuse, forecast, joint):
    path, q = fixture
    ref = role_support.parse(role_support.run(support, path, joint, q))
    data = role_reuse.execute(reuse, path, "joint" if joint else "role", q)
    control = role_reuse.compare(data, ref, joint)
    rows = []
    for mode, (tape, table) in role_seed.decode(forecast).items():
        old = control[mode, "Meeting"]
        require(all(tape[k] == old[k] for k in ("mass", "forward", "reverse")), "tape")
        require(all(table[k]["peak"] == old[k] for k in role_reuse.VARIANTS), "price")
        cuts = {k: table[k]["peak"] for k in SEEDS}
        rows.append(
            dict(
                projection=mode,
                policy="Meeting",
                **old,
                **cuts,
                expected={k: table[k] for k in SEEDS},
            )
        )
    return rows


def export(root):
    raw = role_seed.PACKET.read_bytes()
    require(digest(raw) == PIN, "seed forecast revision")
    packet = json.loads(raw)
    role_seed.verify(packet)
    root.mkdir()
    with TemporaryDirectory() as d:
        base, reuse = Path(d) / "support", Path(d) / "reuse"
        subprocess.run(
            [
                "rustc",
                "--edition=2021",
                "-O",
                "-Dwarnings",
                "-C",
                "overflow-checks=yes",
                role_support.SOURCES[0],
                "-o",
                base,
            ],
            check=True,
        )
        role_reuse.compile_profiler(reuse)
        tables = {}
        for name, arm, path, q in role_seed.fixtures():
            kind = name.removeprefix(arm + "-")
            out = root / kind
            if kind not in tables:
                out.mkdir()
                tables[kind] = {}
                (out / "rows.bin").write_bytes(path.read_bytes())
                (out / "packet.json").write_text(
                    json.dumps(q, indent=2, sort_keys=True) + "\n"
                )
            tables[kind][arm] = prices(
                (path, q), base, reuse, packet["stress"][name], arm == "joint"
            )
        for kind, table in tables.items():
            require(len(list(grid(table, "seed"))) == 192, "cut grid")
            (root / kind / "prices.json").write_text(
                json.dumps(table, sort_keys=True) + "\n"
            )


if __name__ == "__main__":
    export(Path(sys.argv[1]))
