"""Audit exact price and activation of compiled OPTIONAL chain controls."""

from collections import Counter
import re

from .experiment import POLICIES
from factor_scope import require

BASE = {"descriptor_bytes", "policy", "packed", "outcome", "us", "out"}
COUNTERS = {"seeks", "counts", "root_requests", "root_declines", "root_keys", "live", "missing",
            "edges", "tail", "forward", "reverse", "owners", "heavy", "parents", "qualified",
            "reverse_finished"}
PREFIX = b"plan_trace strategy=optional-chain "


def decimal(text):
    require(re.fullmatch("0|[1-9][0-9]*", text))
    return int(text)


def costs(row):
    direct, reverse = row["forward"], row["reverse"]
    shared = row["counts"] + row["seeks"] - direct - reverse
    cap = 2 * row["edges"] if row["tail"] > 1 else 0
    return shared, direct, reverse, cap


def check(mode, t):
    require(mode in POLICIES and set(t) == (COUNTERS | {"descriptor_bytes"}))
    require(all(type(n) is int and n >= 0 for n in t.values()))
    require(t["descriptor_bytes"] > 0)
    require(t["missing"] <= t["live"] <= t["missing"] + t["edges"])
    require(t["qualified"] <= t["parents"] and t["heavy"] <= t["owners"])
    require(t["owners"] + t["heavy"] <= t["tail"])
    require(t["root_declines"] <= t["root_requests"] <= int(mode == "packed"))
    if t["root_requests"] > t["root_declines"]:
        require(t["live"] == t["root_keys"])
    else:
        require(not t["root_keys"])
    shared, direct, reverse, full = costs(t)
    require(shared >= 0 and direct <= full and direct % 2 == 0)
    # A paused candidate can still be waiting for its first degree.
    require(reverse >= 2 * t["owners"] + t["parents"] + t["qualified"])
    require(t["reverse_finished"] in (0, 1))
    if not reverse:
        require(not t["reverse_finished"] and not t["owners"] and not t["parents"])
    if not full:
        require(not reverse)
    elif mode == "chain":
        require(direct == full and not reverse)
    elif mode == "chain-reverse":
        require(not direct and reverse and t["reverse_finished"])
    elif t["reverse_finished"]:
        require(direct < reverse <= full)
    else:
        require(direct == full == reverse)


def trace(raw, mode):
    """Keep absent counters distinct from successful zero-work controls."""
    require(mode == "off" or mode in POLICIES)
    events = [line for line in raw.splitlines() if line.startswith(PREFIX)]
    if not events:
        return ("off" if mode == "off" else "unreported"), None
    require(len(events) == 1 and mode in POLICIES)
    tokens = events[0][len(PREFIX):].decode("ascii").split()
    require(tokens[:2] == ["patterns=0", "in=1"])
    pairs = [entry.split("=", 1) for entry in tokens[2:]]
    require(all(len(pair) == 2 for pair in pairs))
    fields = dict(pairs)
    require(len(fields) == len(pairs))
    state = fields.get("outcome")
    require(state in ("budget", "overflow", "accepted"))
    require(set(fields) == (BASE if state == "budget" else BASE | COUNTERS))
    require(fields["policy"] == POLICIES[mode] and fields["packed"] == str(int(mode == "packed")))
    require(fields["out"] == str(int(state == "accepted")))
    decimal(fields["us"])
    data = {key: decimal(v) for key, v in fields.items() if key in COUNTERS or key == "descriptor_bytes"}
    require(data["descriptor_bytes"] > 0)
    if state != "budget":
        check(mode, data)
    return state, data


def coupled(front, back, race):
    """A complete triple must share inputs, baseline and the cheaper correction price."""
    for tag, item in zip(("chain", "chain-reverse", "chain-race"), (front, back, race), strict=True):
        check(tag, item)
    for key in ("descriptor_bytes", "live", "tail", "missing", "edges"):
        require(front[key] == back[key] == race[key])
    h, f, _, _ = costs(front)
    base, _, r, _ = costs(back)
    shared, forward, reverse, _ = costs(race)
    require(h == base == shared and reverse == min(f, r))
    require(bool(race["reverse_finished"]) == (0 < r <= f))
    if 0 < r <= f:
        for key in ("owners", "heavy", "parents", "qualified"):
            require(back[key] == race[key])
        require(forward + reverse <= 2 * r - 1)
    else:
        require(forward + reverse == 2 * f)
    cheapest = h + min(f, r)
    actual = shared + forward + reverse
    require(cheapest <= actual <= 2 * cheapest - h)
    return Counter(triples=1, shared=h, root=h + f, reverse=h + r, race=actual, minimum=cheapest,
                   root_cheaper=int(f < r), inverse_cheaper=int(r < f), tied=int(r == f),
                   no_correction=int(f == 0), winners_from_reverse=int(0 < r <= f))
