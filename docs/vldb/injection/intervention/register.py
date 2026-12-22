"""Register the two chronologies and checksums without opening HDT or FOQ files."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from . import build, policy, wire
from ...cardinality import java, volume_acquire, volume_checked
from ...cardinality.capture import canonical
from audit_pack import parse, require, same
from prepare import digest

EVIDENCE = java.RESULTS / "wd-product-probes/intervention"
LIMITS = dict(heap_mib=1280, cpu=1, cache=1 << 21, live_queries=58, minimum_live_seconds=365,
              base_seconds=1700, replay_seconds=1820, live_arm_seconds=155, query_seconds=4,
              repeat_seconds=20, phase_seconds=[1360, 1450, 1550],
              replay_query_watchdog=60, replay_total_watchdog=1700, live_total_seconds=120,
              minimum_free_kib=15_850_000)


def empty():
    """Names, absent count, node codes, route cache, keys and values."""
    h = sha256(bytes(16))
    block = bytes(64 << 10)
    size = LIMITS["cache"]
    for _ in range(2):
        h.update(size.to_bytes(8, "big"))
        for _ in range(size * 8 // len(block)):
            h.update(block)
    return h.hexdigest()


def assignments(model, queries):
    live, control = model.earlier()
    base = policy.commands(model.historical)
    roster = model.registration["roster"]
    packets = dict(BASE=base, LIVE_BASE=policy.commands(live), LIVE_HINT=live)
    checksums = {name: digest(wire.packet(name, queries, roster, calls))
                 for name, calls in packets.items()}
    return live, dict(fixed_sha256=checksums, assignments=digest(canonical(base)),
                      old_selections=control, live_ranks=[roster.index(c["key"]) for c in live])


def prepare(source, tool, directory):
    record = policy.checked()
    runtime, queries, streams, metadata, generated = build.prepare(source, tool, directory, record)
    model = policy.model(source, record, streams, metadata)
    live, order = assignments(model, queries)
    graph, libraries = java.dependencies()
    files = ("initial.json", "first-use.json", "conservation.json")
    plan = dict(format="hdt-cache-state-v1", version=policy.TARGET, inputs=volume_acquire.PIN,
                previous=volume_checked.RECEIPT, limits=LIMITS, tables=model.graph, graph=graph,
                jars=digest(canonical(libraries)), generated=generated, compiled=metadata,
                previous_scores={name: digest((policy.EARLIER / name).read_bytes()) for name in files},
                order=order, empty=empty())
    return plan, runtime, model, queries, live


def sealed(plan):
    require(same(plan, parse((EVIDENCE / "registration.json").read_bytes())), "changed registration")
    return digest(canonical(plan))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("source", "tool", "build"):
        parser.add_argument(argument, type=Path)
    parser.add_argument("--verify", action="store_true")
    options = parser.parse_args()
    plan, *_ = prepare(options.source.resolve(), options.tool.resolve(), options.build.resolve())
    if options.verify:
        sealed(plan)
    print(json.dumps(plan, indent=2, sort_keys=True))
