"""Post hoc explanation for six shared-hit errors. The registered estimates stay untouched."""
import argparse
import json
from pathlib import Path

from clip_plan import panels, schedule
from clip_price import Session, expectations
from overlap_graph import Layout
from overlap_price import batches
from role_checks import records, require
from role_release import read


class Returning(Session):
    def groups(self, source, info):
        # The leading memo check and the trailing hint already ran in
        # physical(). With rolling execution, a target can now reorder the
        # eight memo slots before the source rechecks the hinted last rank.
        last = (source.end-1)//256

        def enter(rank):
            if rank == last and source.start//256 != last:
                self.clock.promote(last)

        return batches(source, *info["domain"], info["single"], on_frame=enter)


def explain(path):
    study = read(path / "physical.json.gz")
    graph = Layout(study["setup"]["snapshot"])
    predictions = expectations(graph, panels(graph), Returning)
    errors = []
    jobs = [job for job in schedule() if job[0] == "diagnostic"]
    checked = 0
    for item, expected, job in zip(study["samples"], predictions, jobs, strict=True):
        require(item["job"] == job, "wrong schedule")
        if item["status"] != "ok":
            continue
        for phase, (reply, estimate) in enumerate(zip(records(item["samples"])["sample"], expected, strict=True)):
            checked += 1
            for key in ("hits", "misses", "reads", "bytes", "evictions"):
                if reply[key] != estimate.get(key, 0):
                    errors.append([job, phase, key, estimate.get(key, 0), reply[key]])
    return dict(post_hoc=True, calls=checked, errors=errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(explain(args.folder), sort_keys=True, indent=2))
