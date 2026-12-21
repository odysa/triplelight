"""Prospective cache-boundary transfer. Import the original synthetic collector unchanged."""
import argparse
from pathlib import Path
import subprocess
import sys


SOURCE = "cf750de224ce0d6e8a247a8ba2ee5eea54ba96da"
WORKER = "b525238a570b28e29054272c47db8e84c023ab15fa736bd2a473174068b57e58"
PANELS = ((11, "both"), (12, "both"), (31, "split"), (32, "split"),
          (41, "roles"), (42, "roles"), (115, "fixed"), (116, "fixed"))
MODES = {f"{mb}-{policy}-{variant}": (mb, policy, variant)
         for mb, variant in PANELS for policy in ("hybrid", "fence")}
# From measured synthetic spans, without observations at the prospective capacities.
ROLE = {2: 348667, 3: 349526, 4: 349526, 6: 349617, 7: 349051, 8: 349384,
        9: 349526, 10: 349384, 11: 349051}


def net(cache, shares):
    groups = (2 * cache) // (3 * shares)
    return max(0, 98304 * groups - 640)


def predict(i, mb, policy, variant):
    owner, pso = net(mb, 7), net(mb, 8)
    flags = dict(guard=not pso, requested=0, rollback=0, parts=0)
    if not pso or i == 1:
        return dict(route="decline", **flags)
    if i in (0, 5, 12):
        return dict(route="postings", **flags)
    if policy == "hybrid" and i in (2, 3, 4, 6, 8):
        return dict(route="target", **flags)
    needed = ROLE[i] if variant in ("roles", "both") else 1 << 20
    flags["requested"] = needed
    if needed > owner:
        if variant in ("split", "both"):
            credits = (owner, pso, owner, owner) if i == 10 else (owner, owner, pso, owner)
            taken = 0
            for portion in credits:
                flags["parts"] += 1
                taken += portion
                if taken >= needed:
                    break
            if taken < needed:
                flags["rollback"] = taken
                return dict(route="decline", **flags)
        else:
            return dict(route="decline", **flags)
    route = "fence" if i < 9 else ("adaptive" if policy == "hybrid" else "window")
    return dict(route=route, **flags)


def registration(trial):
    base = trial.registration()
    order = [(i, arm) for i in range(len(base["queries"])) for arm in MODES]
    trial.require(len(order) == 208)
    forecast = [predict(i, *MODES[arm]) for i, arm in order]
    return dict(base, cache=[mb for mb, _ in PANELS], arms=list(MODES), attempts=len(order),
                schedule=trial.digest(trial.encoded(order)), prediction=forecast)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="clean checkout of the original worker")
    parser.add_argument("--capture", nargs=3, metavar=("LOADER", "WORKER", "OUTPUT"), type=Path)
    parser.add_argument("--rebuilt", action="store_true", help="permit a local rebuild at the pinned revision")
    args = parser.parse_args()
    root = args.source.resolve()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root).decode().strip()
    if revision != SOURCE or subprocess.check_output(["git", "status", "--porcelain"], cwd=root):
        raise ValueError("worker source mismatch")
    sys.path.insert(0, str(root / "bench/vldb/wdbench"))
    import packed_role_capture as trial

    plan = registration(trial)
    print("registration", trial.digest(trial.encoded(plan)), "schedule", plan["schedule"], flush=True)
    if args.capture:
        loader, worker, output = (p.resolve() for p in args.capture)
        if not args.rebuilt:
            trial.require(trial.release(worker, "wdbench-ids", SOURCE)["sha256"] == WORKER)
        # Bind only the capacity schedule. The old collector still validates source and
        # binaries, reconstructs the store, configures each worker and keeps all attempts.
        trial.MODES = MODES
        trial.registration = lambda: plan
        trial.collect(loader, worker, output, 15 << 30)


if __name__ == "__main__":
    main()
