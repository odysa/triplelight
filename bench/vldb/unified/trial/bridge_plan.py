"""A physical comparison, with no synthetic fallback for a missing reader."""

from dataclasses import dataclass
from pathlib import Path

import bridge_grammar as grammar
import bridge_points as points
import order_policy as prior
from order_siblings import SIBLINGS, GROUP_GRANT
from resources import identity
from scale_policy import require

ORDERS = ("spo", "pos", "pso", "osp", "sop", "ops")
GRAMMAR = ("spo", "pos", "ops")
BUILD = {
    "A": (),
    "D": ("pos", "spo"),
    "E": ("spo",),
    "P": ("spo", "pos"),
    "F": ("spo", "pos"),
}
TOOLS = {
    "A": ("production-feed",),
    "D": ("stream", "d-replay"),
    "E": ("tile",),
    "P": ("points",),
    "F": ("ingest", "f-replay"),
}
MIXED = {
    "TL_SUCCINCT_INVENTORY": "mixed",
    "TL_SUCCINCT_RANK": "support",
    "TL_SUCCINCT_PIVOT": "adaptive",
}
SOURCES = (
    *prior.SOURCES,
    "order_siblings.py",
    "bridge_grammar.py",
    "bridge_points.py",
    "bridge_plan.py",
    "bridge_limits.py",
    "bridge_check.py",
    "bridge_run.py",
)


@dataclass(frozen=True)
class Phase:
    arm: str
    state: str
    action: str
    rows: int
    streamed: bool = True

    @property
    def name(self):
        return self.state + "-" + self.action

    @property
    def orders(self):
        return BUILD[self.arm] if self.action == "build" else (self.action,)

    @property
    def inputs(self):
        names = [SIBLINGS.get(o, o) for o in self.orders]
        if self.arm != "A" and self.action != "build":
            names.append("image")
        return names

    def worker(self, suite, image, census, source):
        n, s = str(self.rows), str(source["census"]["spo"]["subjects"])
        if self.arm == "A":
            return ["/usr/bin/sha256sum"]
        if self.arm == "E":
            job = "occurstrict256" if self.action == "build" else self.action
            return [suite / "tile", image, "native", job, n]
        if self.arm == "D":
            if self.action == "build":
                return configured(
                    MIXED,
                    suite / "stream",
                    "build",
                    n,
                    s,
                    str(prior.MIB),
                    "-",
                    "@second",
                    image,
                )
            return configured(
                prior.READER,
                suite / "d-replay",
                self.action,
                image,
                n,
                str(prior.GRANT),
            )
        if self.arm == "P":
            args = [*map(str, points.dimensions(source)), str(grammar.GRANT)]
            if self.action == "build":
                return [
                    suite / "points",
                    "native",
                    "-",
                    "@second",
                    image,
                    *args,
                    str(source["limits"]["P"]["image_ceiling"]),
                ]
            return [suite / "points", "native-" + self.action, image, *args, "-"]
        cap = str(grammar.CAP)
        if self.action == "build":
            limits = source["limits"]["F"]
            return [
                suite / "ingest",
                "catalog",
                "guarded",
                "native-bounded",
                "file",
                "-",
                cap,
                "@second",
                image,
                census / "spo/stdout",
                census / "pos/stdout",
                str(limits["vector_ceiling"]),
                str(limits["image_ceiling"]),
            ]
        mode = "spo" if self.action == "spo" else "native-" + self.action
        return [
            suite / "f-replay",
            mode,
            image,
            cap,
            str(grammar.GRANT),
            str(grammar.SWEEP),
            "-",
        ]


def configured(settings, *args):
    return ["/usr/bin/env", *(f"{k}={v}" for k, v in settings.items()), *args]


def schedule(arm, rows):
    require(arm in BUILD, "unknown comparison")
    if BUILD[arm]:
        yield Phase(arm, "cold", "build", rows)
    orders = GRAMMAR if arm == "F" else ORDERS
    for state in ("cold", "warm"):
        for order in orders:
            yield Phase(arm, state, order, rows)


def design():
    return dict(
        schema="checked-physical-streams-v1",
        phases={k: [p.name for p in schedule(k, prior.SOURCE_ROWS)] for k in BUILD},
        scripts={k: identity(Path(__file__).parent / k) for k in SOURCES},
        deadline_s=prior.DEADLINE,
        address_bytes=prior.ADDRESS_BYTES,
        scratch_reserve=prior.RESERVE,
        regroup_grant=GROUP_GRANT,
        d_build=MIXED,
        d_read=prior.READER,
        e_limit=256,
        f_rows=grammar.CAP,
        f_bytes=grammar.GRANT,
        f_sweep=grammar.SWEEP,
        tools={k: list(v) for k, v in TOOLS.items()},
    )
