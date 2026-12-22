"""Replay the fixed source panel with all tracing isolated from processing."""
import argparse
from pathlib import Path

from clip_collect import archive, collect
from role_checks import require
from role_release import digest
from source_plan import fixed


SEAL = "da378fd8ef0f8c18b1cc33622924cd07a47085180b5eaac1ad5789723f8e13ea"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "loader", "worker", "folder", "output"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    plan, estimates = fixed()
    require(digest(plan) == SEAL and digest(estimates) == plan["forecast"], "registration drift")
    collect(args.source, args.loader, args.worker, args.revision, args.folder, plan=plan, seal=SEAL)
    archive(args.folder, args.output, seal=SEAL)
