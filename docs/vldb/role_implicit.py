"""Forecast two-mask dispatch and all simultaneous payload peaks from the frozen cut ledger."""

from collections import Counter
import json
import sys

from . import role_small as small, role_lineup as lineup, role_trail as trail
from .role_costs import require
from .role_prices import digest


CUTS = "20f7a0d932ced9681db64594cc4e52ff4952cca96e6cc57b252be054608f917e"
PACKET = small.PACKET.with_name("implicit.json")
FIELDS = ("largest_axis", "header", "cursor_extra", "extra_peak", "occupied", "capacity")


def header(width):
    """Width includes at most one absent class on each axis, before any promotion."""
    require(width >= 0, "negative axis")
    if width <= 32 or width > 128:
        return 16
    return 24 if width <= 64 else 40


def estimate(width, row, cuts, size):
    """Overlay the fixed header on each observed simultaneous occupied and usable subtotal."""
    column = 0 if width > 128 else 2
    occupied = row["occupied"]
    capacity = max(row["growth"], row["capacity"])
    for count, fields in enumerate(cuts, 1):
        occupied = max(occupied, row["occupied"] + count*size + fields[column])
        capacity = max(capacity, row["capacity"] + count*size + fields[column+1])
    return (width, size, size if cuts else 0, max(row["growth"], row["capacity"] + len(cuts)*size),
            occupied, capacity)


def controls(width, row, cuts):
    now = estimate(width, row, cuts, header(width))
    old = [estimate(width, row, cuts, small.cursor_bytes(width, compact)) for compact in (False, True)]
    return now, *old


def load_frozen():
    require(digest(small.PACKET.read_bytes()) == CUTS, "different activation ledger")
    packet = json.loads(small.PACKET.read_bytes())
    small.verify(packet)
    return packet, json.loads(trail.PACKET.read_bytes()), json.loads(lineup.PACKET.read_bytes())


def generate():
    tape, history, orders = load_frozen()
    packet = dict(cuts=CUTS, fields=list(FIELDS))
    summaries = {}
    for family in ("panels", "extras"):
        family_rows = packet[family] = {}
        for name, key, width, row, cuts in small.trials(tape[family], history[family], orders[family]):
            now, finger, compact = controls(width, row, cuts)
            counts = Counter(n=1, active=int(bool(cuts)), fallback=int(width > 128))
            for arm, old in (("finger", finger), ("small", compact)):
                for i in (3, 4, 5):
                    delta = old[i] - now[i]
                    require(delta >= 0, "header regression")
                    label = arm+"_"+FIELDS[i]
                    counts[label+"_lower"] = int(delta > 0)
                    counts[label+"_saved"] = delta
                if not cuts or width > 128 or (arm == "small" and width <= 16):
                    require(old[2:] == now[2:], "changed control")
            for i in (4, 5):
                difference = now[i] - small.peak(row, cuts, i-4, 16)
                counts[FIELDS[i]+"_above_map"] = int(difference > 0)
            band = next((str(k) for k in (16, 32, 64, 128) if width <= k), "fallback")
            for group in (family, family+"/"+band):
                summaries.setdefault(group, Counter()).update(counts)
            family_rows.setdefault(name, []).append(" ".join(map(str, (*key, *now))))
        require(summaries[family]["n"] == (1248 if family == "panels" else 960), "coverage")
    return packet, summaries


def verify():
    packet, groups = generate()
    require(json.loads(PACKET.read_bytes()) == packet, "different implicit forecast")
    return groups


def decode(lines):
    result = {}
    for line in lines:
        mode, policy, star, *values = line.split()
        key = mode, policy, int(star)
        require(key not in result, "duplicate price")
        result[key] = dict(zip(FIELDS, map(int, values), strict=True))
    return result


if __name__ == "__main__":
    data = generate()[0] if sys.argv[1:] == ["--generate"] else verify()
    print(json.dumps(data, indent=2, sort_keys=True))
