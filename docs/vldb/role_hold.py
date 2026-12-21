"""Check the post-GR G6 Early campaigns against frozen prices and measured GR peaks."""

from collections import Counter
import json
from pathlib import Path
import sys

from .role_costs import require
from .role_native import check, predict
from .role_native_v2 import VARIANTS
from .role_prices import DEFAULT, cases, digest
from .role_retire_native import Forecast, ORDER, PAIRED, inputs
from .role_retirement import peaks


def audit(root):
    forecasts = Forecast()
    columns = [("Early", name) for name in VARIANTS]
    retained = DEFAULT.with_name("native-v2.json").read_bytes()
    retired = DEFAULT.with_name("retirement.json").read_bytes()
    plans = json.loads(retained)["campaigns"]
    gr = json.loads(retired)["campaigns"]
    reports, stats = {}, Counter()
    for graph, arm, label, ref, checksum, grid in inputs():
        if graph not in cases(True):
            continue
        expected = {("Early", mode): predict("Early", values["direct"])
                    for mode, values in grid.items()}
        trace = {}
        run = check(root / label, arm, ref, checksum, expected, schedule=columns,
                    positions=True, detail=trace)
        group = "yago" if arm == "role" else "yago-joint"
        require(run["pins"] == plans[f"{group}/{graph}-resume"]["pins"],
                "different G6 image, trial binary or packet")
        require(run["completed"] == len(columns), "missing response")
        run["peaks"] = []
        for _, mode in columns:
            rows = forecasts.paired(graph, arm, "Early", mode)
            values = peaks(rows)
            measured = trace["Early", mode]["search"]["peak_records"]
            require(measured == values["held"], "incorrect Early prediction")
            run["peaks"].append(measured)
            slot = PAIRED.index("Early") * len(ORDER) + ORDER.index(mode)
            for policy in ("retire", "defer", "both"):
                other = gr[policy + "/" + label]
                require(other["pins"]["image"] == run["pins"]["image"]
                        and other["pins"]["packet"] == run["pins"]["packet"],
                        "not the same image and packet")
                require(values[policy] == other["peaks"][slot], "changed GR result")
            stats.update(held=1, forward_starts=len(rows), saved_starts=values["unopened"],
                         lower_retire=int(values["retire"] < measured),
                         lower_defer=int(values["defer"] < measured),
                         lower_both_vs_retire=int(values["both"] < values["retire"]))
        reports[label] = run
    return dict(g6=digest(retained), gr=digest(retired), summary=stats, campaigns=reports)


if __name__ == "__main__":
    folder, = sys.argv[1:]
    print(json.dumps(audit(Path(folder)), indent=2, sort_keys=True))
