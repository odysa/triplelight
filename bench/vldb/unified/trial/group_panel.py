"""Isolate role partition construction with the same binary and output bytes."""

import argparse
import json
from pathlib import Path
import platform

if __package__:
    from .resources import cache, identity, run
else:
    from resources import cache, identity, run


MODES = ("reference", "independent", "subjects", "objects")


def save(path, obj):
    with path.open("x") as stream:
        print(json.dumps(obj, separators=(",", ":"), sort_keys=True), file=stream)


def execute(args):
    args.output.mkdir()
    pins = {k: identity(getattr(args, k)) for k in ("binary", "source", "expected")}
    settings = {"TL_SUCCINCT_CUTS": "span"}
    modes = ("subjects", "sparse", "refine") if args.refinement else MODES
    if args.bands:
        modes = ("subjects", "refine", "bands", "ranked")
    schedule = [*modes, *reversed(modes)]
    save(
        args.output / "plan.json",
        dict(
            schema="fiber-build-v1",
            pins=pins,
            settings=settings,
            machine=platform.machine(),
            os=platform.system(),
            jobs=schedule,
            input_cache=args.cache,
            timeout=args.timeout,
        ),
    )
    failures = 0
    for i, mode in enumerate(schedule):
        root = args.output / str(i)
        root.mkdir()
        image = root / "image"
        state = cache([args.source], args.cache)
        save(root / "cache.json", state)
        if state.get("verified") is False:
            meta = {"status": "cache_misspecification"}
        else:
            flags = (
                settings if mode == "reference" else dict(settings, TL_FIBER_BUILD=mode)
            )
            meta = run(
                root,
                [args.binary, "G-role", "build", args.source, image],
                flags,
                args.timeout,
                sample=True,
            )
        save(root / "resources.json", meta)
        status = meta["status"]
        if image.exists():
            actual = identity(image)
            save(root / "image.json", actual)
        else:
            actual = None
        if status == "ok":
            try:
                row = json.loads((root / "stdout").read_bytes())
                if actual != pins["expected"]:
                    status = "image_mismatch"
                elif (
                    row["format"] != "unified-build-v1"
                    or row["engine"] != "role-fibers"
                    or row["size"]["total"] != actual["bytes"]
                    or row["input_rows"] * 24 != pins["source"]["bytes"]
                ):
                    status = "wrong_accounting"
            except (KeyError, TypeError, ValueError):
                status = "invalid"
        save(root / "verdict.json", status)
        # Only identical fresh copies of the retained image can be removed.
        if status == "ok":
            image.unlink()
        else:
            failures += 1
        print(args.output.name, i, mode, status, flush=True)
    if any(identity(getattr(args, k)) != h for k, h in pins.items()):
        raise ValueError("input changed")
    return int(failures > 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("binary", "source", "expected", "output"):
        p.add_argument(k, type=Path)
    p.add_argument("--timeout", type=int, default=300)
    p.add_argument("--cache", choices=["cold", "warm", "unknown"], default="unknown")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--refinement", action="store_true")
    group.add_argument("--bands", action="store_true")
    opts = p.parse_args()
    if opts.timeout <= 0:
        p.error("timeout must be positive")
    raise SystemExit(execute(opts))
