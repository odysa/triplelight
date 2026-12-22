"""Counterfactual dense map payloads, including map writes and overlapped vector growth."""

from collections import Counter
import json

from . import role_dense_trace as trace, role_front as front, role_terminal as terminal
from .role_costs import require
from .role_implicit_width import slots


ARMS = ("clip", "rust", "full", "exact", "oracle")


def decode(line):
    mode, policy, star, left, right, *values = line.split()
    require(mode != "Stream" and values[:5] == ["0"]*5, "missing origin")
    require(len(values) % 5 == 0, "partial transition")
    widths = int(left), int(right)
    require(0 <= min(widths) <= max(widths) <= 128, "different width")
    transitions = []
    for i in range(5, len(values), 5):
        code, begin, reserved, table, usable = map(int, values[i:i+5])
        tag, rank = divmod(code, 256)
        op, d = divmod(tag-1, 2)
        require(0 <= op <= 2 and rank < widths[d] and 0 <= begin <= table <= usable
                and begin <= reserved <= usable, "invalid price segment")
        transitions.append((op, d, rank, 8*reserved, 8*table, 8*usable))
    return (mode, policy, int(star)), widths, transitions


def next_size(arm, previous, axis, limit):
    if arm == "exact":
        return previous+1
    if arm == "full":
        return axis
    if arm == "oracle":
        return limit
    if arm == "rust":
        return max(4, previous*2)
    require(arm == "clip", "unknown growth policy")
    return min(axis, max(1, previous*2))


class Dense:
    """Each axis has live and closed vectors. Four byte lanes per existing factor slot."""

    def __init__(self, widths, arm, limits=(0, 0, 0, 0)):
        self.widths = widths
        self.arm = arm
        self.limits = limits
        header = front.header(max(widths))
        self.size = [336+header]*2 + [header//2]*2
        self.members = [[] for _ in self.size]
        self.position = [[128]*widths[i % 2] for i in range(4)]
        self.capacity = [0]*4
        self.maximum = [0]*4
        self.work = Counter()

    def append(self, i, rank):
        require(self.position[i][rank] == self.position[i ^ 2][rank] == 128, "duplicate")
        rows = self.members[i]
        old = 0
        if len(rows) == self.capacity[i]:
            old = self.capacity[i]
            self.capacity[i] = next_size(self.arm, old, self.widths[i % 2], self.limits[i])
            require(old < self.capacity[i], "owner overflow")
            self.work["allocations"] += 1
            self.work["copied"] += self.size[i]*old
        self.position[i][rank] = len(rows)
        rows.append(rank)
        self.work["push_bytes"] += self.size[i]
        self.work["map_writes"] += 2
        self.maximum[i] = max(self.maximum[i], len(rows))
        return old*self.size[i]

    def remove(self, i, rank):
        index = self.position[i][rank]
        rows = self.members[i]
        require(index < len(rows) and rows[index] == rank, "absent cursor")
        moved = rows.pop()
        if moved != rank:
            rows[index] = moved
            self.position[i][moved] = index
            self.work["swaps"] += 1
            self.work["relocated"] += self.size[i]
            self.work["map_writes"] += 2
        # Invalidate the forward mapping and the former inverse tail.
        self.position[i][rank] = 128
        self.work["map_writes"] += 2

    def step(self, op, d, rank):
        if op == 0:
            return self.append(d, rank)
        if op == 1:
            self.remove(d, rank)
            return self.append(d+2, rank)
        self.remove(d if self.position[d][rank] != 128 else d+2, rank)
        return 0


def maximize(bill, **costs):
    for name, value in costs.items():
        bill[name] = max(bill[name], value)


def simulate(widths, transitions, arm, limits=(0, 0, 0, 0)):
    pool = Dense(widths, arm, limits)
    work = pool.work
    work["map_init"] = 4*sum(widths)
    h = front.header(max(widths))
    last = [0, 0]
    for op, d, rank, start, table, usable in transitions:
        discarded = pool.step(op, d, rank)
        work["ends"] += int(op == 1)
        lengths = list(map(len, pool.members))
        occupied = sum(q*s for q, s in zip(lengths, pool.size, strict=True))
        capacity = sum(q*s for q, s in zip(pool.capacity, pool.size, strict=True))
        present, active = sum(lengths), sum(lengths[:2])
        shadow = 336*active+(h+24)*present
        require(shadow-occupied == 24*present+(h//2)*(present-active), "pair identity")
        charges = [lengths[i]+lengths[i+2] for i in range(2)]
        old = 0
        if charges[d] > last[d]:
            old = last[d]
            last[d] = slots(charges[d])
        high = 336*active+(h+24)*sum(last)
        maximize(work, present=present, active=active, closed=present-active,
                 boxed=shadow, boxed_slots=high, boxed_growth=high+old*(h+24),
                 tables=table, usable=usable, with_tables=shadow+table, with_slots=high+usable,
                 occupied=occupied, capacity=capacity, transient=capacity+discarded,
                 joined=occupied+table, steady=capacity+usable,
                 together=capacity+max(usable, start+discarded))
    return work, pool.maximum



def forecasts(widths, transitions, prior):
    default, limits = simulate(widths, transitions, "clip")
    for name in ("ends", "present", "active", "closed", "boxed", "boxed_slots",
                 "boxed_growth", "with_tables", "with_slots", "usable"):
        require(default[name] == prior[name], (name, default[name], prior[name]))
    require(default["tables"] == prior["occupied"], "different discovery pressure")
    variants = {"clip": default}
    for name in ARMS[1:]:
        work, same = simulate(widths, transitions, name, limits)
        require(same == limits, "growth changed liveness")
        variants[name] = work
    floor = variants["oracle"]["capacity"]
    for name, work in variants.items():
        require(work["occupied"] <= floor <= work["capacity"] <= work["transient"],
                ("invalid table sizes", name))
        require(work["occupied"] == default["occupied"] <= work["boxed"], "occupied comparison")
        require(work["transient"] >= floor and work["steady"] >= variants["exact"]["steady"],
                "violated monotone reservation floor")
    return variants


def contrasts(item, setup):
    item = item.copy()
    for field in ("joined", "with_tables"):
        item[field+"_all"] = setup["occupied"]+item[field]
    for field in ("steady", "with_slots", "together"):
        item[field+"_all"] = max(setup["growth"], setup["capacity"]+item[field])
    totals = Counter(n=1, empty=int(not item["present"]))
    for left, right in (("boxed", "occupied"), ("boxed_slots", "capacity"),
                        ("boxed_growth", "transient"), ("with_tables", "joined"),
                        ("with_slots", "steady"), ("with_slots_all", "steady_all")):
        totals[right+"_lower"] = int(item[right] < item[left])
        totals[right+"_higher"] = int(item[right] > item[left])
    totals.update(item)
    return totals


def audit(data):
    require(data["inputs"] == trace.inputs(), "changed driver or reference")
    costs = json.loads(terminal.PACKET.read_bytes())
    history = json.loads(terminal.trail.PACKET.read_bytes())
    totals = {}
    for family in ("panels", "extras"):
        require(set(data[family]) == set(costs[family]), "panel roster changed")
        for label, lines in data[family].items():
            earlier = terminal.decode(costs[family][label])
            fixed = terminal.trail.decode(history[family][label])
            seen = set()
            for line in lines:
                key, widths, rows = decode(line)
                require(earlier[key]["largest_axis"] == max(widths), "wrong widths")
                try:
                    jobs = forecasts(widths, rows, earlier[key])
                except ValueError as exc:
                    raise ValueError((label, key, exc)) from exc
                mode, policy, star = key
                for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                    require((view, policy, star) not in seen, "duplicate replay")
                    seen.add((view, policy, star))
                    for arm, work in jobs.items():
                        values = contrasts(work, fixed[key])
                        for name in (family, family+"/"+policy):
                            totals.setdefault(name, {}).setdefault(arm, Counter()).update(values)
            require(seen == {k for k, v in earlier.items() if v["largest_axis"] <= 128},
                    "different eligible cohort")
    return totals


if __name__ == "__main__":
    print(json.dumps(audit(trace.read()), sort_keys=True, indent=2))
