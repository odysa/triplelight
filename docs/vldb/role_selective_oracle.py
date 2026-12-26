"""Compare each selective shape's lexicographic objective with the interval solver."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import role_regret_study as prior, role_selective as model, role_selective_table as table
from .role_costs import require
from .role_prices import digest


SOURCE = Path(__file__).with_suffix(".rs")


def audit():
    header = prior.SOURCE.read_text().split("fn feasible(")[0]
    code = header.encode() + SOURCE.read_bytes()
    with TemporaryDirectory() as root:
        target = Path(root)/"verify"
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                        "-o", target, "-"], input=code, check=True)
        optima = subprocess.check_output([target])
    require(len(optima) == 2*8001, "missing optima")
    for i, (n, m) in enumerate(model.spans()):
        rule = model.select(n, m)
        require((rule.slack, rule.low) == tuple(optima[2*i:2*i+2]), (n, m))
    pool, profile = model.shapes()
    return dict(table.report(pool, profile, table.encode(pool, False), table.encode(pool, True)),
                oracle=digest(code), optima=digest(optima))


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
