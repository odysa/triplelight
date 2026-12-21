"""Frozen builders, readers and phases for the single-copy order comparisons."""

from dataclasses import asdict, dataclass
from pathlib import Path

from resources import identity
from scale_policy import ADDRESS_BYTES, SAMPLE, SOURCE_ROWS, TIMEOUT

SUBJECTS = 92_498_623
PREDICATES = 8_604
MIB = 22_528
GRANT = MIB << 20
RESERVE = 4 << 30
DEADLINE = 2700
ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")
MATERIALIZED = {
    "TL_SUCCINCT_BUILD": "fused",
    "TL_SUCCINCT_ASSEMBLY": "emit",
    "TL_SUCCINCT_AXIS": "ternary-price",
    "TL_SUCCINCT_SWEEP": "all",
    "TL_SUCCINCT_SWEEP_MIB": "1792",
    "TL_SUCCINCT_WIDE": "ordinal",
    "TL_SUCCINCT_FORK_SCAN": "all",
    "TL_SUCCINCT_ROUTE": "fan",
    "TL_SUCCINCT_SPILL": "pair",
    "TL_SUCCINCT_SELECT": "table",
    "TL_SUCCINCT_SEEK": "pair",
    "TL_SUCCINCT_ALIGN": "fork-merge",
}
READER = {
    "TL_SUCCINCT_SWEEP": "carry",
    "TL_SUCCINCT_SWEEP_MIB": "9984",
    "TL_SUCCINCT_WIDE": "pages",
    "TL_SUCCINCT_SOURCE": "bounded",
    "TL_SUCCINCT_FORK_SCAN": "merge",
    "TL_SUCCINCT_ROUTE": "fan",
    "TL_SUCCINCT_SPILL": "pair",
    "TL_SUCCINCT_SELECT": "table",
    "TL_SUCCINCT_SEEK": "pair",
    "TL_SUCCINCT_ALIGN": "fork-merge",
}
TOOLS = (
    "relation-trial",
    "stream",
    "checked-stream",
    "order-feed",
    "succinct-replay",
    "production-feed",
)
PACKET = ("manifest.json", "queries.json", "expected.json")
SOURCES = (
    "order_policy.py",
    "order_register.py",
    "order_receipts.py",
    "order_run.py",
    "scale_policy.py",
    "resources.py",
    "matrix.py",
    "scale_audit.py",
    "scale_feed.py",
    "flow_checks.py",
    "flow_meter.py",
    "field.py",
    "questions.py",
    "../../layout_trials.py",
)


@dataclass(frozen=True)
class Phase:
    arm: str
    action: str

    @property
    def name(self):
        return self.arm + "-" + self.action

    @property
    def full(self):
        return self.arm == "full"

    @property
    def streamed(self):
        return self.full or self.arm.endswith("stream")

    @property
    def rows(self):
        return SOURCE_ROWS if self.full else SAMPLE

    @property
    def timeout(self):
        return DEADLINE if self.full else TIMEOUT

    @property
    def orders(self):
        if self.action == "build" and self.full:
            return ("pos", "spo")
        if self.action in ORDERS:
            return (self.action,)
        return ()

    @property
    def state(self):
        if self.action == "proof":
            return "unknown"
        return "warm" if self.action == "warm" else "cold"

    @property
    def space(self):
        if self.action == "build":
            return (14 if self.full else 5) << 30
        return self.rows * 24 if self.action == "sort" else 0

    def inputs(self):
        if self.action == "build":
            if self.full:
                return self.orders
            return ("pos.bin", "rows.bin") if self.streamed else ("rows.bin",)
        if self.action == "sort":
            return ("rows.bin",)
        if self.action in ORDERS:
            return (self.action if self.full else "rows.bin", "image")
        return ("image",)

    def spec(self):
        return {
            **asdict(self),
            "orders": list(self.orders),
            "cache": self.state,
            "inputs": list(self.inputs()),
            "rows": self.rows,
            "seconds": self.timeout,
            "extra_disk": self.space,
        }


def schedule(part):
    if part == "native":
        return [Phase("full", a) for a in ("build", "verify", "spo", "pos")]
    if part != "projection":
        raise ValueError("unknown packet")
    tasks = []
    for start, name in enumerate(("batch", "stream", "stream", "batch")):
        arm = str(start) + "-" + name
        if name == "stream":
            tasks.append(Phase(arm, "sort"))
        tasks.extend(Phase(arm, a) for a in ("build", "proof", "cold", "warm"))
    # Independent full-order test on a fixed launch. Do not pick a
    # successful launch after inspecting failures.
    tasks.extend(Phase("1-stream", a) for a in ORDERS)
    return tasks


def tools(root):
    return {k: identity(root / k) for k in TOOLS}


def design():
    return dict(
        schema="succinct-order-v1",
        programs={f: identity(Path(__file__).parent / f) for f in SOURCES},
        address_bytes=ADDRESS_BYTES,
        sampled_pipe_rss=ADDRESS_BYTES,
        disk_reserve=RESERVE,
        grant=GRANT,
        subject_bound=SUBJECTS,
        materialized=MATERIALIZED,
        reader=READER,
        panels={
            key: [s.spec() for s in schedule(key)] for key in ("projection", "native")
        },
    )
