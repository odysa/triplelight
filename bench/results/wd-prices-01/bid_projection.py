"""Validate the fixed session projection before reporting or exporting any fields."""
from pathlib import Path

import bid_schema as s
from lx_schema import ABORTS, BODY, EVENTS, PIPE, SNAP, CONTROLS

MAX_SIZE = 32 << 20
NAMES = frozenset((*s.ARMS, *s.MODES, *s.CACHES, *s.CASES,
                   *ABORTS, *BODY, *PIPE, "match", "mismatch", "incomplete",
                   "agree", "complete", "exited_between_requests"))

# Every name carried over from the independently graded input must also be
# approved here. In particular a new diagnostic field needs explicit review.
KEYS = frozenset((
    "policy", "mode", "cache", "block", "position", "slot", "advice", "rc",
    "elapsed_ns", "bracket_ns", "before", "before_ns", "after", "after_ns",
    "gap_ns", "peer", "cold", "ids", "workers", "samples",
    "case", "start", "status", "wall_ns", "cgroup", "reference", "aborted",
    "worker_exit", "bytes", "observed_rows", "typed_rows", "blank_nodes",
    "ids_ns", "http_ns", "id_rows", "http_status", "controls", "reason",
    "ready", "final", *SNAP, *EVENTS, *(e + "_delta" for e in EVENTS), *CONTROLS,
))


def project(value):
    """Closed vocabulary in addition to the contextual schema and type checks."""
    if type(value) is dict:
        s.require(value.keys() <= KEYS, "unapproved field")
        return {k: project(v) for k, v in value.items()}
    if type(value) is list:
        return list(map(project, value))
    if type(value) is str:
        s.require(value in NAMES, "unapproved name")
    else:
        s.require(value is None or type(value) in (int, bool), "unapproved scalar")
    return value


def sanitized(raw, expected):
    s.require(0 < len(raw) <= MAX_SIZE and s.digest(raw) == expected, "session digest")
    s.require(raw.endswith(b"\n"), "truncated session")
    panel = [project(s.decode(line)) for line in raw[:-1].split(b"\n")]
    s.require(b"".join(map(s.encoded, panel)) == raw, "noncanonical projection")
    s.check_panel(panel)
    for row in panel:
        # The private clock witness places both inner stamps strictly inside
        # the outer interval and all successive observations strictly apart.
        s.require(row["bracket_ns"] > row["elapsed_ns"], "clock nesting")
        s.require(row["position"] == 0 or row["gap_ns"] > 0, "observation overlap")
    return panel


def read(path, expected):
    path = Path(path)
    s.require(path.is_file() and not path.is_symlink(), "expected regular session file")
    with path.open("rb") as f:
        return sanitized(f.read(MAX_SIZE + 1), expected)
