"""Fixed positive controls on the same snapshot and query text as the HTTP packet."""

from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yago_http"))
from http_sensitivity import subset
from protocol import FROZEN, PUBLISHED, RELEASES, digest, policy, registered, require, schedule


GROUPS = {
    "C": ("TL_CRJ", "TL_CRJ_FACTOR", "TL_CRJ_FRAME", "TL_CRJ_SWEEP"),
    "F": ("TL_FACTOR_COUNT",),
    "P": ("TL_REPR_INTERSECT", "TL_PACKED_BORROW", "TL_PACKED_GAPS", "TL_PACKED_LAYOUT",
          "TL_PACKED_SOURCE", "TL_PACKED_TAIL"),
}
POLICIES = tuple("".join(k for i, k in enumerate(GROUPS) if bits & (1 << i)) or "base" for bits in range(8))
MODES = ("ids", "owned")
TRACED = ("base", "CFP")


def settings(name):
    require(name in POLICIES, "unknown query flags")
    values = policy()["query"]["auto"]
    return {key: values[key] for k, keys in GROUPS.items() if k in name for key in keys}


def executions(scale):
    """Every treatment has a complementary position within its own surface."""
    keys = sorted(POLICIES, key=lambda k: sha256(("YAGO/7/" + k).encode()).digest())
    for stage in (0, 1):
        for surface in MODES[::(-1 if stage else 1)]:
            reverse = (scale == "expanded") ^ (surface == "owned") ^ bool(stage)
            for key in keys[::-1] if reverse else keys:
                yield dict(stage=stage, mode=surface, arm=key)
    for key in TRACED:
        yield dict(stage=2, mode="ids", arm=key)


def selections(scale):
    data, specs, texts = registered(scale)
    specs = {k: s for k, s in specs.items() if k.startswith("id-") or k in ("graph", "predicates")}
    require(len(specs) == 108 and (scale != "expanded" or specs == subset()[1]), "HTTP packet changed")
    return data, specs, texts


def plan():
    require(settings("CFP") == policy()["query"]["auto"], "incomplete policy split")
    return dict(format="yago-embedded-positive-v1", targets=FROZEN, revision=RELEASES["candidate"],
                settings={k: settings(k) for k in POLICIES}, builder=policy()["build"],
                cache_mib=128, memory_mib=128, timeout=8, max_rows=50_000, max_bytes=32 << 20,
                http=digest(PUBLISHED / "summary.json"))


def original(scale):
    report = json.loads((PUBLISHED / "summary.json").read_bytes())
    return report["graphs"][scale]["builds"]["candidate"]["metrics"]["snapshot"]


def slots(specs, traced):
    return [(p, k) for p, k in schedule(specs) if not traced or p in {"open", "check", "first"}]
