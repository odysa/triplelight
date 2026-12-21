"""Run and re-read the two mirrored 100M relation panels independently of the source store."""

import argparse
import json
from pathlib import Path
import resource
from types import SimpleNamespace

import matrix
from resources import identity
from scale_audit import replay, summarize
from scale_policy import (
    ADDRESS_BYTES,
    ARMS,
    PASSES,
    STARTS,
    TIMEOUT,
    boot,
    design,
    freeze,
    oracle,
    read,
    require,
)


def limited():
    memory, hard = resource.getrlimit(resource.RLIMIT_AS)
    require(
        hard == resource.RLIM_INFINITY or hard >= ADDRESS_BYTES, "worker memory limit"
    )
    require(
        memory == resource.RLIM_INFINITY or memory >= ADDRESS_BYTES,
        "process memory limit",
    )
    resource.setrlimit(resource.RLIMIT_AS, (ADDRESS_BYTES, ADDRESS_BYTES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def execute(root, binary, source):
    header = freeze(root, binary, source, root / "packet")
    require(header["design"] == read(root / "design.json"), "changed registration")
    require(header["boot"] == read(root / "host.json")["boot"], "reboot")
    require(header["release"] == read(root / "host.json")["binary"], "binary drift")
    require(resource.getpagesize() == 4096, "unexpected page size")
    limited()
    matrix.save(root / "binding.json", header)
    args = SimpleNamespace(
        source=source,
        binary=binary,
        arms=ARMS,
        starts=STARTS,
        timeout=TIMEOUT,
        packet=root / "packet",
        output=root / "runs",
        input_cache="cold",
        cache=PASSES,
        discard_images=False,
    )
    # After each start, re-check its retained logs before releasing that image.
    # Leave every failed or disagreeing image in place.
    packet, gold, _ = matrix.packet(args.packet, header["dump"])
    args.output.mkdir()
    plan = header["design"]
    matrix.save(
        args.output / "design.json",
        dict(
            schema="relation-matrix-v1",
            dump=header["dump"],
            native=None,
            packet=header["packet"],
            order=plan["launches"],
            cache=args.cache,
            binary=header["release"],
            boot=header["boot"],
            input_cache=args.input_cache,
            system="Linux",
            arch="x86_64",
            limit_s=TIMEOUT,
            python=header["python"],
        ),
    )
    signatures = {}
    for start, arms in enumerate(plan["launches"]):
        for arm in arms:
            name = f"{start:02}-{arm}"
            folder = args.output / name
            require(boot() == header["boot"], "boot changed")
            print("start", name, flush=True)
            ok = matrix.trial(args, arm, folder, packet, gold, header["dump"])
            if ok:
                try:
                    observed = summarize(folder, arm, plan, gold)
                    image = folder / "image"
                    signature = identity(image)
                    require(
                        signature == observed["phases"][0]["image"]
                        and signatures.setdefault(arm, signature) == signature,
                        "image changed",
                    )
                    # Keep one reference for a separate mirrored construction panel.
                    if arm != "G-build-ranked" or start != 0:
                        image.unlink()
                except (
                    ValueError,
                    KeyError,
                    IndexError,
                    OSError,
                    TypeError,
                    ArithmeticError,
                ) as error:
                    ok = False
                    matrix.save(folder / "audit-error.json", dict(error=str(error)))
            print(name, "ok" if ok else "review", flush=True)
    require(boot() == header["boot"], "boot changed")
    require(header == freeze(root, binary, source, args.packet), "input drift")
    reduction = replay(root, args.output, args.packet)
    matrix.save(root / "matrix.json", reduction)
    print(reduction["starts"], flush=True)
    return 0 if set(reduction["starts"]) == {"ok"} else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("plan", "oracle", "measure", "replay"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--binary", type=Path)
    args = parser.parse_args()
    if args.task == "plan":
        matrix.save(args.root / "design.json", design())
        return 0
    if args.task == "oracle":
        require(args.source is not None, "need source directory")
        limited()
        print("checked", oracle(args.source / "rows.bin", args.root / "packet"))
        return 0
    if args.task == "replay":
        report = replay(args.root, args.root / "runs", args.root / "packet")
        require(read(args.root / "matrix.json") == report, "changed matrix")
        print(json.dumps(report, sort_keys=True))
        return 0
    require(
        args.binary is not None and args.source is not None, "need binary and source"
    )
    return execute(args.root, args.binary, args.source)


if __name__ == "__main__":
    raise SystemExit(main())
