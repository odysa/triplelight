"""Cross isolated relation recipes on a frozen, independently answered packet."""

import argparse
import json
import os
from pathlib import Path
import platform
import sys

from resources import cache, identity, run

PRIMARY = ("native", "A", "B", "C", "D", "E", "F", "one", "cyclic", "six")
SLICES = {"BUILD": "fused", "SLICES": "priced", "LEAVES": "256"}
SUCCINCT = {
    "D-fused": {"BUILD": "fused"},
    "D-priced": SLICES,
    "D-pair": dict(SLICES, SEEK="pair"),
    "D-word": dict(SLICES, SEEK="pair", INTERSECT="word"),
    "D-rows": dict(SLICES, SEEK="pair", INTERSECT="word", CERTIFICATES="rows"),
}
CUTS = {
    "D-span": "D",
    "G-role-span": "G-role",
    "G-joint-span": "G-joint",
    "G-role-fold-span": "G-role-fold",
    "G-joint-fold-span": "G-joint-fold",
}
WALKS = {
    f"{name}-{walk}": (name, walk)
    for name in ("G-role", "G-joint", "G-role-span", "G-joint-span")
    for walk in ("page", "step", "both")
}
GAPS = {
    f"{name}-{gap}": (name + "-both", gap)
    for name in ("G-role-span", "G-joint-span")
    for gap in ("bounded", "aliases", "owners")
}
VARIANTS = {
    "D-fixed": (
        "D-span",
        dict(
            TL_SUCCINCT_SWEEP="all",
            TL_SUCCINCT_ROUTE="fan",
            TL_SUCCINCT_SPILL="pair",
            TL_SUCCINCT_POS="compact",
            TL_SUCCINCT_SELECT="table",
        ),
    ),
    **{
        f"G-build-{mode}": ("G-role-span-bounded", {"TL_FIBER_BUILD": mode})
        for mode in ("subjects", "refine", "bands", "ranked")
    },
}
ABLATIONS = (
    *VARIANTS,
    *GAPS,
    *WALKS,
    *CUTS,
    *SUCCINCT,
    "G-role",
    "G-joint",
    "G-role-fold",
    "G-joint-fold",
    "E-anchors",
    "E-anchors-fold",
    "E-pruned",
    "F-flat",
    "F-runs",
    "F-runs-forward",
    "F-runs-reverse",
    "F-vertical",
    "F-horizontal",
    "F-minimum",
)


def engine(arm):
    if arm in VARIANTS:
        return engine(VARIANTS[arm][0])
    if arm in GAPS:
        return engine(GAPS[arm][0])
    if arm in WALKS:
        return engine(WALKS[arm][0])
    if arm == "native":
        return "A"
    return "D" if arm in SUCCINCT else CUTS.get(arm, arm)


def options(arm):
    if arm in VARIANTS:
        base, flags = VARIANTS[arm]
        return dict(options(base), **flags)
    if arm in GAPS:
        name, gap = GAPS[arm]
        return dict(options(name), TL_FIBER_GAP=gap)
    if arm in WALKS:
        name, walk = WALKS[arm]
        return dict(options(name), TL_FIBER_WALK=walk)
    if arm in CUTS:
        return {"TL_SUCCINCT_CUTS": "span"}
    return {("TL_SUCCINCT_" + k): v for k, v in SUCCINCT.get(arm, {}).items()}


def schedule(arms, count):
    if len(arms) != len(set(arms)) or not arms or count < 1:
        raise ValueError("unique arms and positive starts required")
    for start in range(count):
        shift = (start // 2) % len(arms)
        order = arms[shift:] + arms[:shift]
        yield order[::-1] if start % 2 else order


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def save(path, obj):
    with path.open("x") as out:
        print(json.dumps(obj, sort_keys=True, separators=(",", ":")), file=out)


def packet(folder, dump):
    requests, answers = (folder / k for k in ("queries.json", "expected.json"))
    queries = json.loads(requests.read_bytes())
    gold = json.loads(answers.read_bytes())
    require(len(gold) == len(queries) > 0, "packet length")
    pins = {f.name: identity(f)["sha256"] for f in (requests, answers)}
    manifest = folder / "manifest.json"
    if manifest.exists():
        meta = json.loads(manifest.read_bytes())
        require(
            meta["files"] == pins and meta["input_sha256"] == dump["sha256"],
            "packet identity",
        )
    for i, (q, a) in enumerate(zip(queries, gold)):
        require(list(q) == [a["op"]] and a["slot"] == i, "query order")
    return requests, gold, pins


def validate(result, gold, proof):
    header, *rows = map(json.loads, result.read_bytes().splitlines())
    require(
        header["queries"] == len(gold) == len(rows) and header["proof"] == proof,
        "incomplete operation log",
    )
    fields = ["slot", "rows", "fold", "scalar"]
    if proof:
        fields.append("sha256")
    bad = [
        i
        for i, (a, b) in enumerate(zip(gold, rows))
        if any(a[k] != b[k] for k in fields)
    ]
    require(not bad, "incorrect slots " + repr(bad))
    return header


def trial(args, arm, folder, queries, gold, dump, *, reuse=None):
    image = folder / "image"
    native = arm == "native"
    binary = [args.binary, engine(arm)]
    env = options(arm)
    record = {"arm": arm, "settings": env, "requests": len(gold), "phases": []}
    rows = args.source / "rows.bin"
    store = args.source / "db"
    folder.mkdir()

    def phase(action, coldness, inputs, paths):
        root = folder / str(len(record["phases"]))
        receipt = {"action": action, "status": "not_started"}
        record["phases"].append(receipt)
        state = cache(inputs, coldness)
        receipt["cache"] = state
        if state.get("verified") is False:
            receipt["status"] = "cache_misspecification"
            return None
        flags = dict(env)
        if action == "proof":
            flags.update(
                TRIPLELIGHT_TRACE_BLOCK_CACHE="1", TRIPLELIGHT_TRACE_DERIVED="1"
            )
        measured = run(
            root,
            [*binary, action, *paths],
            flags,
            args.timeout,
            sample=action == "build",
        )
        receipt.update(measured)
        if measured["status"] != "ok":
            return None
        stdout = root / "stdout"
        if action == "build":
            info = json.loads(stdout.read_bytes())
            receipt["image"] = identity(image)
            require(
                info["size"]["total"] == receipt["image"]["bytes"]
                and info["input_rows"] * 24 == dump["bytes"],
                "incorrect image size or row count",
            )
        else:
            info = validate(stdout, gold, action == "proof")
        receipt["header"] = info
        return info

    try:
        if reuse is not None:
            require(not native, "attached store cannot reuse an image")
            image, verified = reuse
            require(identity(image) == verified["image"], "reused image drift")
            record["reused"] = verified["image"]
            built = {"size": verified["sections"]}
            files = [image]
        elif native:
            image = store
            files = sorted(f for f in image.iterdir() if f.is_file())
        else:
            built = phase("build", args.input_cache, [rows], [rows, image])
            if not built:
                return False
            files = [image]
        info = phase("proof", "unknown", files, [image, queries])
        if not info:
            return False
        require(info["native"] == native, "wrong reader")
        if not native:
            require(info["size"] == built["size"], "image changed on reopen")
        for state in args.cache:
            measured = phase("time", state, files, [image, queries])
            if measured:
                require(measured["size"] == info["size"], "different timed image")
        return all(p["status"] == "ok" for p in record["phases"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        record["error"] = str(exc)
        return False
    finally:
        save(folder / "receipt.json", record)


def execute(args):
    dump = identity(args.source / "rows.bin")
    queries, gold, pins = packet(args.packet, dump)
    native_file = args.source / "native.json"
    base = json.loads(native_file.read_bytes()) if native_file.exists() else None
    if base:
        require(
            base["dump_sha256"] == dump["sha256"]
            and base["dump_bytes"] == dump["bytes"],
            "native dump drift",
        )
        require(
            identity(args.source / "db/dictionary.unified")["sha256"]
            == base["dictionary_sha256"],
            "dictionary drift",
        )
    require(base is not None or "native" not in args.arms, "native receipt required")
    order = list(schedule(tuple(args.arms), args.starts))
    boot = Path("/proc/sys/kernel/random/boot_id")
    start_boot = boot.read_text().strip() if boot.is_file() else None
    args.output.mkdir()
    save(
        args.output / "design.json",
        dict(
            schema="relation-matrix-v1",
            dump=dump,
            native=base,
            packet=pins,
            order=order,
            cache=args.cache,
            binary=identity(args.binary),
            boot=start_boot,
            input_cache=args.input_cache,
            system=platform.system(),
            arch=platform.machine(),
            limit_s=args.timeout,
            python=list(sys.version_info[:3]),
            pid=os.getpid(),
        ),
    )
    failures = 0
    for start, arms in enumerate(order):
        for arm in arms:
            if start_boot:
                require(start_boot == boot.read_text().strip(), "system boot changed")
            name = f"{start:02}-{arm}"
            target = args.output / name
            ok = trial(args, arm, target, queries, gold, dump)
            failures += int(not ok)
            print(name, "ok" if ok else "failed", flush=True)
            if ok and args.discard_images and arm != "native":
                (target / "image").unlink()
    print("failed starts", failures)
    return int(failures != 0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("binary", "source", "packet", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--arms", nargs="+", choices=PRIMARY + ABLATIONS, default=PRIMARY)
    p.add_argument("--starts", type=int, default=2)
    p.add_argument("--timeout", type=int, default=600)
    p.add_argument(
        "--input-cache", choices=["unknown", "cold", "warm"], default="unknown"
    )
    p.add_argument(
        "--cache", choices=["unknown", "cold", "warm"], nargs="+", default=["unknown"]
    )
    p.add_argument("--discard-images", action="store_true")
    config = p.parse_args()
    require(config.timeout > 0, "nonpositive deadline")
    raise SystemExit(execute(config))
