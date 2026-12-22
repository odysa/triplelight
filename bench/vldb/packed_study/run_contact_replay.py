"""Compare the revised names in the release to the original contact experiment.

Keep production of the primary receipt and its precommitted source check
entirely separate. Neither worker is a substitute for the other.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from run_contact_check import CODE, MEMORY, ROOT, check, load
from stream_certificate import require


COPY = ROOT / "run-contact-replay.json"
ARCHIVE = "081b742bf47451311763c661c7835a4d1ce06932cf7df389d84871b69c78d189"
REVISION = {
    **CODE,
    "run_contact.py": "481debfc321ca962b73f333030fdbe4f0adad88b9cdac9ee3974e731ddc9761f",
}


def compare(path):
    check()
    primary = load(ROOT / "run-contact.json")
    if path == COPY:
        require(sha256(COPY.read_bytes()).hexdigest() == ARCHIVE, "changed replay")
    trial = load(path)
    require(
        set(primary) == set(trial) and trial["sources"] == REVISION, "replay source"
    )
    for field in ("protocol", "control", "main", "status"):
        require(trial[field] == primary[field], f"mismatch in {field}")
    r = trial["resources"]
    require(
        0 < r["wall_ns"] <= 1200 * 10**9
        and 0 < r["peak_rss"] <= MEMORY
        and r["user"] > 0
        and r["system"] >= 0,
        "replay budget",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("copy", type=Path, nargs="?", default=COPY)
    compare(cli.parse_args().copy)
    print("Both aggregate panels agree with the original receipt")
