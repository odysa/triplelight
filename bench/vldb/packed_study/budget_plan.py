"""Freeze the local owner, peer and scalar controls for the native V5 read-budget probe."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path


ENGINE = "bb85d4647e59329ed529484df74e6d232eeb692a"
TEST = "disk_index::packed::tests::budget_probe::measure"
MAX_READ = 262144
NET = 589824 - 776
PRESSURE = (None, 0, 32, 64, 128, 192, 256)
CASES = (("one", 1024, 19), ("short", 4096, 19), ("thin", 16640, 0),
         ("wide", 65536, 19), ("three", 32768, 17), ("empty", 16640, 4))
ARMS = ("cursor", "off", "split", "split_frame", "frame",
        *(str(n*1024) for n in (8, 16, 32, 64, 128, 192, 224, 240, 256)))


def flags(arm):
    explicit = arm if arm.isdecimal() else "frame" if "frame" in arm else "off"
    result = dict(TL_PACKED_TAIL="stream", TL_PACKED_LAYOUT="adaptive", TL_PACKED_SOURCE="all",
                  TL_PACKED_SCRATCH="single", TL_PACKED_TARGET_LIMIT="span", TL_PACKED_BOUNDARY="off",
                  TL_PACKED_TRACE="1", TRIPLELIGHT_TRACE_BLOCK_CACHE="1", TL_PACKED_OVERLAP="words",
                  TL_PACKED_BORROW="split" if arm.startswith("split") else "0",
                  TL_PACKED_SOURCE_FLOOR=explicit, TL_PACKED_FETCH="off", TL_PACKED_RETAIN_SOURCE="off",
                  RAYON_NUM_THREADS="1", RUST_TEST_THREADS="1")
    return dict(result, TL_BUDGET_CURSOR="1") if arm == "cursor" else result


def case(name, rows, shift):
    # Permanent independent sorted-ID oracle. The third list moves every
    # target position congruent to 16 modulo 48 forwards by one.
    live = [1 + (i << (4+shift)) for i in range(rows)
            if name != "empty" and (name != "three" or i % 3 != 1)]
    answer = sha256(b"".join(v.to_bytes(8, "little") for v in live)).hexdigest()
    lengths = [rows, 17*rows] + ([18*rows] if name == "three" else [])
    lanes = [dict(rows=n, width=27+32*(shift+(12 if i == 0 else 8)), frames=n//256)
             for i, n in enumerate(lengths)]
    source = lanes[0]
    payload = source["frames"]*source["width"]
    ceiling = min(MAX_READ, payload) if source["frames"] <= 64 else MAX_READ
    # All rows are in complete frames. Target clipping includes the
    # physical frame containing the last source and ends on its boundary.
    target = min(MAX_READ, rows//16 * lanes[1]["width"])
    fixed = 86016 + target
    ask = fixed + ceiling
    if rows <= 1024:
        fixed = ask = max(ceiling, target) + 12288 + 56*rows + 4096
    return dict(lanes=lanes, count=len(live), digest=answer, fixed=fixed, ask=ask, cap=ceiling,
                single=rows <= 1024, source_bytes=payload)


def allocation(info, arm, held):
    free = NET - 1024*held if held is not None else 1 << 20
    ask, fixed = info["ask"], info["fixed"]
    active = not info["single"] and (arm == "frame" or arm.isdecimal())
    floor = int(arm) if arm.isdecimal() else 6171
    minimum = min(ask, fixed+floor) if active else ask
    if arm == "cursor":
        local = peer = 0
    elif free >= minimum:
        local, peer = min(ask, free), 0
    elif arm.startswith("split"):
        local = 0 if NET >= ask else free
        peer = ask-local
        if peer > NET:
            raise ValueError("extra peers outside registration")
    else:
        local = peer = 0
    used = local + peer
    cap = info["cap"] - (ask-used) if used else 0
    src = info["lanes"][0]
    grouped = (src["frames"]-1)//(cap//src["width"])+1 if used else 0
    return dict(credit=free, local=local, borrowed=peer, minimum=minimum, cap=cap,
                active=active, grouped_calls=grouped, packed=int(bool(used)))


@lru_cache(maxsize=1)
def plan():
    fixtures = {name: case(name, n, shift) for name, n, shift in CASES}
    expected = {arm: {key: [allocation(info, arm, held) for held in PRESSURE] for key, info in fixtures.items()}
                for arm in ARMS}
    probe = Path(__file__).with_name("budget_probe.rs")
    return dict(engine=ENGINE, probe=sha256(probe.read_bytes()).hexdigest(), cases=fixtures,
                arms=ARMS, flags={arm: flags(arm) for arm in ARMS}, pressures=PRESSURE,
                ordinal=list(fixtures), expected=expected, repeats=2, timeout_seconds=180)


if __name__ == "__main__":
    print(json.dumps(plan(), indent=2, sort_keys=True))
