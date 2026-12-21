"""Check the exact exposed-alias gaps on tiny sorted SPO graphs with the G6 trial."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .role_costs import require
from .role_arrays import ROW


def run(binary, arm, action, *paths):
    env = dict(os.environ, TL_SUCCINCT_CUTS="span", TL_FIBER_GAP="bounded", TL_FIBER_WALK="both")
    return json.loads(subprocess.check_output([binary, arm, action, *paths], env=env))


def one(binary, arm, count, miss):
    require(count == 1 if miss else count >= 2, "expected a singleton miss or multiple owners")
    seed, goal = 2 * count + 1, count
    edges = [(seed, 0, x) for x in range(1, seed)]
    for i in range(1, count + 1):
        edges += [(seed + i, 1, x) for x in (i, count + i)]
    if miss:
        goal = 4 * count + 1
        edges.append((goal, 0, goal))
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        rows, image, request = [directory / name for name in ("rows", "image", "job")]
        rows.write_bytes(b"".join(ROW.pack(*r) for r in sorted(edges)))
        run(binary, arm, "build", rows, image)
        attempts = 0
        for positions in (True, False):
            for mode in ("Marks", "Stream"):
                streamed = mode == "Stream"
                extra = (count if miss else count - 1) if streamed else 0
                peak = 7 + count + (int(streamed) if miss else extra)
                job = dict(predicate=0, left=[[seed, 1]], right=[[goal, 1]], star=False,
                           projection=mode, policy="Forward", positions=positions,
                           mask_words=4096, owner_keys=4096)
                for limit in (peak - 1, peak):
                    request.write_text(json.dumps(dict(job, records=limit)))
                    row = run(binary, arm, "reach", image, request)
                    attempts += 1
                    require(row["schema"] == "fiber-reach-v2", "expected G6")
                    if limit < peak:
                        require(row["failure"] == "query-Budget" and "mass" not in row,
                                "wrong refusal")
                        continue
                    counters = row["search"]
                    require(row["mass"] == str(int(not miss)), "wrong mass")
                    require(counters["events"] == [count + int(miss), 0], "wrong steps")
                    require(counters["peak_records"] == peak, "wrong peak")
                    require(counters["alias_reads"] == extra, "wrong alias exposure")
                    require(counters["suppressed"] == (extra if miss else 0), "wrong skips")
        return attempts


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    checked = sum(one(exe, a, d, e)
                  for a in ("G-role", "G-joint")
                  for d, e in ((1, True), (2, False), (8, False), (256, False)))
    print(f"Verified {checked} G6 calls.")
