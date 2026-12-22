"""Run and independently re-read the high-fanout, mixed and all-order evidence."""

import argparse
import json
from pathlib import Path
from platform import machine, system
import resource
from shutil import disk_usage

import fanout
from matrix import save
from rescue_audit import PANELS, check_run, inspect, replay
from rescue_plan import Archive, design, recipes
from resources import cache, identity, run
from scale_policy import boot, read, require
from scale_run import limited


def measure(target, cmd, env, seconds, state, image, action):
    pages = cache([cmd[-2]], state)
    ph = dict(action=action, cache=pages)
    if pages.get("verified") is False:
        return dict(ph, status="cache_misspecification")
    build = action == "build"
    ph.update(run(target, cmd, env, seconds, sample=build))
    for name in ("stdout", "stderr"):
        ph[name] = identity(target / name)
    if ph["status"] == "ok":
        with (target / "stdout").open("rb") as lines:
            ph["header"] = json.loads(lines.readline())
        if build:
            ph["image"] = identity(image)
    return ph


def panel(folder, plan, part, arm, spec, binary, inputs, image, dataset, prior):
    """Proof admission precedes either process clock. Build only once per start."""
    queries, gold, pins = dataset
    record = dict(
        arm=arm,
        command=spec.command,
        settings=spec.settings,
        historical=spec.historical,
        seconds=plan["phases"][part],
        packet=pins,
        requests=len(gold),
        phases=[],
    )
    env = spec.settings
    folder.mkdir()

    def launch(action, state, source, paths):
        target = folder / str(len(record["phases"]))
        flags = env
        if action == "proof":
            flags = dict(
                env, TRIPLELIGHT_TRACE_BLOCK_CACHE="1", TRIPLELIGHT_TRACE_DERIVED="1"
            )
        cmd = [binary, spec.command, action, *paths]
        seconds = plan["phases"]["build"] if action == "build" else record["seconds"]
        phase = measure(target, cmd, flags, seconds, state, image, action)
        record["phases"].append(phase)
        return inspect(target, phase, spec.engine, source, gold)

    try:
        if prior is None:
            prior = launch("build", plan["input"], inputs.dump, [inputs.rows(), image])
            if prior["status"] != "ok":
                return None
        else:
            record["reused"] = prior["image"]
        require(identity(image) == prior["image"], "wrong reopened image")
        source = dict(prior["image"], sections=prior["sections"])
        proof = launch("proof", plan["proof"], source, [image, queries])
        if proof["status"] == "ok":
            for state in plan["cache"]:
                launch("time", state, source, [image, queries])
        require(identity(image) == prior["image"], "changed image")
        return prior
    except (
        ValueError,
        TypeError,
        KeyError,
        ArithmeticError,
        IndexError,
        OSError,
    ) as exc:
        record["error"] = str(exc)
        raise
    finally:
        save(folder / "receipt.json", record)


def bind(root, archive, binary, legacy):
    require(
        system() == "Linux"
        and machine() == "x86_64"
        and resource.getpagesize() == 4096,
        "host",
    )
    require(boot() == archive.boot, "reboot")
    archive.check_inputs(legacy)
    require(design() == read(root / "design.json"), "protocol drift")
    return dict(
        plan=identity(root / "design.json"),
        release=identity(binary),
        legacy=identity(legacy),
        boot=boot(),
        fanout=identity(root / "fanout/manifest.json"),
    )


def check_binding(root, archive):
    binding = read(root / "binding.json")
    require(
        read(root / "design.json") == design()
        and binding["plan"] == identity(root / "design.json"),
        "unbound protocol",
    )
    require(
        binding["boot"] == archive.boot and binding["legacy"] == archive.release,
        "bound reference",
    )
    require(binding["release"] == read(root / "release.json"), "release drift")
    require(
        binding["fanout"] == identity(root / "fanout/manifest.json"),
        "changed challenge",
    )
    _, gold, pins = archive.packet(root, "fanout", 0)
    meta = read(root / "fanout/manifest.json")
    require(
        len(gold) == meta["requests"] == design()["requests"]["fanout"]
        and meta["files"] == pins,
        "fanout scope",
    )


def attempt(archive, root, plan, start, arm, spec, binary):
    name = f"{start:02}-{arm}"
    print("start", name, flush=True)
    base = root / "runs" / name
    image = archive.image(spec.reuse) if spec.reuse else base / "image"
    prior = archive.build(0, spec.reuse) if spec.reuse else None
    for part in PANELS:
        dataset = archive.packet(root, part, start)
        folder = base if part == "mixed" else base / part
        prior = panel(
            folder, plan, part, arm, spec, binary, archive, image, dataset, prior
        )
        if prior is None:
            break
    observed, prior = check_run(base, archive, root, plan, start, arm, spec)
    statuses = [p["status"] for p in observed.values()]
    print("checked", name, *statuses, flush=True)
    if prior and arm in ("E-current", "E-combined"):
        require(
            prior["image"] == archive.build(start, "E-anchors-fold")["image"],
            "unexpected E bytes",
        )
    if not spec.reuse and set(statuses) == {"ok"}:
        require(identity(image) == prior["image"], "final image")
        image.unlink()


def execute(root, archive, binary, legacy):
    limited()
    manifest = bind(root, archive, binary, legacy)
    save(root / "binding.json", manifest)
    check_binding(root, archive)
    plan = design()
    arms = recipes()
    (root / "runs").mkdir()
    for start, names in enumerate(plan["launches"]):
        for arm in names:
            spec = arms[arm]
            # Keep independent arms scheduled after a malformed answer.
            # Input, boot and free-space checks remain hard preconditions.
            require(
                boot() == archive.boot and disk_usage(root).free >= plan["min_free"],
                "preflight",
            )
            try:
                attempt(
                    archive,
                    root,
                    plan,
                    start,
                    arm,
                    spec,
                    legacy if spec.historical else binary,
                )
            except (
                ValueError,
                TypeError,
                KeyError,
                ArithmeticError,
                IndexError,
                OSError,
            ) as error:
                name = f"{start:02}-{arm}"
                base = root / "runs" / name
                base.mkdir(exist_ok=True)
                save(
                    base / "rejected.json",
                    dict(name=name, reason=type(error).__name__, detail=str(error)),
                )
                print("rejected", name, type(error).__name__, flush=True)
    require(manifest == bind(root, archive, binary, legacy), "changed inputs")
    result = replay(root, archive, plan, arms)
    save(root / "report.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("plan", "prepare", "measure", "replay"))
    parser.add_argument("root", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--legacy", type=Path)
    args = parser.parse_args()
    root = args.root
    archive = Archive(args.archive)
    if args.task == "plan":
        save(root / "design.json", design())
        return 0
    if args.task == "replay":
        check_binding(root, archive)
        result = replay(root, archive, design(), recipes())
        require(read(root / "report.json") == result, "altered report")
        print(json.dumps(result["totals"], sort_keys=True))
        return 0
    require(args.binary and args.legacy, "need historical and candidate releases")
    if args.task == "prepare":
        limited()
        require(
            design() == read(root / "design.json") and boot() == archive.boot,
            "registration",
        )
        archive.check_inputs(args.legacy)
        save(root / "release.json", identity(args.binary))
        fanout.prepare(archive.rows(), root / "fanout", archive.excluded, archive.hot)
        return 0
    result = execute(root, archive, args.binary, args.legacy)
    print(json.dumps(result["totals"], sort_keys=True))
    return int(
        any(set(v["timed_queries"]) != {"ok"} for v in result["totals"].values())
    )


if __name__ == "__main__":
    raise SystemExit(main())
