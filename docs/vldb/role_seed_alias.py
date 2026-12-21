"""Pre-register physical controls missing from the normal and k=128 panels."""

from pathlib import Path
import json
from tempfile import TemporaryDirectory

from . import role_seed
from .role_costs import require
from .role_prices import digest
from .role_reuse import execute
from .role_support_family import write


PIN = role_seed.PACKET.with_name("seed-alias-plan.json")
WORKER = "c1b0caf3c9bb506a0de3f8c777373264964015f721f5b1e324dc088ed5e91002"
SOURCE = "950a19fccfe770682009708ed74fa3f70d207843"
ARMS = ("role", "joint")
CASES = {
    "outgoing": ([(0, 0, 1), (1, 0, 1)], 0, 1),
    "incoming": ([(1, 0, 0), (1, 0, 1)], 1, 0),
    "dead": ([(0, 0, 1)], 1, 0),
    "loop": ([(0, 0, 0)], 0, 0),
}
SETTINGS = dict(TL_SUCCINCT_CUTS="span", TL_FIBER_GAP="bounded", TL_FIBER_WALK="both")
OPTIONS = dict(policy="Meeting", positions=True, retire=True, star=False,
               support="either", owner_keys=2**20, mask_words=2**19)


def validate(case, arm, lines):
    for mode, (common, variants) in role_seed.decode(lines).items():
        aliases = int(case in ("outgoing", "incoming") and arm == "role" and mode != "Raw")
        expected = 35 * int(case != "dead")
        returns = 2 if case == "loop" else aliases
        require(common["aliases"] == aliases and common["returns"] == returns,
                "different positive returns")
        require(common["mass"] == expected and
                all(common[k] == 1 for k in ("forward", "reverse", "f_starts", "r_starts")),
                "unexpected traversal")
        require(all(t["capacity_low"] == t["capacity_high"] for t in variants.values()),
                "capacity nonunique")
        for prefix in ("min", "epoch"):
            delta = variants[prefix+"seed"]["peak"] - variants[prefix+"late"]["peak"]
            dead = case == "dead" and mode != "Raw"
            require(delta == (0 if dead else 2 - returns), (case, mode, prefix, delta))


def registration():
    cases = {}
    with TemporaryDirectory() as work:
        path = Path(work)
        binary = path / "seed"
        role_seed.compile_profiler(binary)
        for case, (edges, s, t) in CASES.items():
            rows = path / "rows.bin"
            write(edges, rows)
            bags = dict(left=[[s, 2], [s, 3]], right=[[t, 7]], predicate=0)
            prices = {arm: execute(binary, rows, arm, bags) for arm in ARMS}
            for arm, lines in prices.items():
                validate(case, arm, lines)
            cases[case] = dict(triples=edges, request=bags, rows_sha256=digest(rows.read_bytes()),
                               prices=prices)
    return dict(schema="positive-seed-checks-v1", binary=WORKER, revision=SOURCE,
                input=digest(role_seed.PACKET.read_bytes()), cases=cases,
                sources={s.name: digest(s.read_bytes()) for s in role_seed.SOURCES},
                settings=SETTINGS, options=OPTIONS, variants=role_seed.VARIANTS,
                metrics=role_seed.METRICS, fields=role_seed.HEAD, offsets=[0, -1],
                attempts=4*2*6*14*2)


def schedule(case):
    for arm in ARMS:
        for mode, (common, prices) in role_seed.decode(case["prices"][arm]).items():
            for method in role_seed.VARIANTS:
                reuse = "separate" if method == "baseline" else method
                for offset in (0, -1):
                    request = dict(case["request"], **OPTIONS, reuse=reuse, projection=mode,
                                   records=prices[method]["peak"] + offset)
                    yield arm, method, offset, request, common, prices[method]


if __name__ == "__main__":
    print(json.dumps(registration(), sort_keys=True, indent=2))
