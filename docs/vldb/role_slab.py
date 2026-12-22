"""Retained and bounded cursor slabs in a shared two-ended descriptor directory."""

from collections import Counter
import json

from . import role_dense as dense, role_slab_access as access
from .role_costs import require
from .role_slab_owner import Indexed, reserve, sealed


ARMS = ("keep1", "keep4", "keep16", "geometric", "drop1", "drop4", "drop16",
        "bounded", "lazy", "turn", "turn1", "turn4", "safe4", "indexed", "turn-index", "turn-tight")


def bound(width, slots, active, header):
    """Largest initialized capacity allowed by the current comparator reserve."""
    require(0 <= active <= min(width, slots), "unfunded active cursor")
    slack = header*(slots-active)+24*max(0, slots-width)
    return min(width, active+slack//(336+header))


class Side:
    """Opposing ends store slab descriptors and closed masks. Hot pages are a stack."""

    def __init__(self, width, header, arm, work):
        require(0 <= width <= 128 and arm in ARMS, "invalid policy")
        self.width, self.header, self.arm, self.work = width, header, arm, work
        self.forward = bytearray([255])*width
        self.inverse = bytearray(width)
        self.page, self.offset = bytearray(width), bytearray(width)
        self.a = self.c = self.limit = self.slots = self.directory = 0
        self.pages = []
        self.single = self.arm in ("turn", "drop1", "keep1")
        self.work["initial_map_writes"] += (2 if self.single else 4)*width

    def resolve(self, rank):
        value = self.forward[rank]
        if value == 255 and self.c < 128:
            return None
        i = value % 128
        closed = value >= 128
        require(i < (self.c if closed else self.a), "stale cursor position")
        require(self.inverse[self.width-1-i if closed else i] == rank, "stale owner")
        if not closed:
            j = self.page[i]
            require(self.offset[i] < self.pages[j], "bad page index")
        return closed, i

    def locate(self, i, closed, rank):
        self.forward[rank] = 128*int(closed)+i
        self.inverse[self.width-1-i if closed else i] = rank
        self.work["owner_writes"] += 2

    def next_limit(self):
        if self.arm == "turn":
            return 1
        if self.arm == "safe4":
            return min(self.a+4, bound(self.width, self.slots, self.a+1, self.header))
        if self.arm in ("bounded", "lazy"):
            return bound(self.width, self.slots, self.a+1, self.header)
        if self.arm == "geometric":
            return min(self.width, max(1, self.limit*2))
        step = int(self.arm[4:]) if self.limit else 1
        return min(self.width, self.limit+step)

    def grow(self):
        end = self.next_limit()
        require(self.a == self.limit < end <= self.width, "invalid page range")
        size = end-self.limit
        self.work["pages"] += 1
        self.work["page_slots"] += size
        if not self.single:
            self.work["coordinate_writes"] += 2*size
        self.work["page_init_bytes"] += (336+self.header)*size
        for i in range(size):
            self.page[self.limit+i] = len(self.pages)
            self.offset[self.limit+i] = i
        self.pages.append(size)
        self.limit = end

    def append(self, rank):
        old, increase = reserve(self, len(self.pages)+self.c)
        if self.a == self.limit:
            self.grow()
        elif self.arm == "turn":
            self.work["park_reuse"] += 1
        self.locate(self.a, False, rank)
        self.a += 1
        self.work["openings"] += 1
        self.work["opened_bytes"] += 336+self.header
        return old, increase

    def leave(self, old, rank, close):
        closed, i = old
        require(not (close and closed), "owner already closed")
        last = (self.c if closed else self.a)-1
        if last != i:
            tail = self.inverse[self.width-1-last if closed else last]
            self.locate(i, closed, tail)
            self.work["closed_swaps" if closed else "live_swaps"] += 1
            self.work["moved_bytes"] += self.header//2 if closed else 336+self.header
        if closed:
            self.c -= 1
        else:
            self.a -= 1
        if close:
            self.locate(self.c, True, rank)
            self.c += 1
            self.work["ends"] += 1
        else:
            self.forward[rank] = 255
            self.work["owner_writes"] += 1
            self.work["retired"] += 1
        if self.arm == "turn":
            require(self.a == 0 and self.c <= 1, "concurrent outer owners")
            if not closed:
                self.work["parks"] += 1
            return
        allowed = self.width
        if self.arm == "lazy":
            allowed = bound(self.width, self.slots, self.a, self.header)
        elif self.arm.startswith("drop") or self.arm in ("bounded", "safe4"):
            allowed = self.a
        max_pages = self.directory-self.c
        if self.arm == "lazy":
            max_pages = min(max_pages, self.a + self.header*self.c//24)
        while self.pages and self.limit-self.pages[-1] >= self.a:
            if len(self.pages) <= max_pages and self.limit <= allowed:
                break
            self.limit -= self.pages.pop()
            self.work["page_releases"] += 1

    def change(self, action, rank):
        previous = self.resolve(rank)
        if action == 0:
            require(previous is None, "duplicate owner")
            return self.append(rank)
        require(previous is not None and action in (1, 2), "absent owner")
        self.leave(previous, rank, action == 1)
        return 0, 0

    def payload(self):
        b = 336+self.header
        if self.arm == "turn" and self.pages and not self.a:
            # Retain a parked singleton, including a cold mask inside it if needed.
            return 24+self.c*(self.header//2), b+24*self.directory
        descriptors = len(self.pages)+self.c
        require(self.a <= self.limit <= self.width and descriptors <= self.directory,
                "shared capacity exceeded")
        return b*self.a+24*descriptors, b*self.limit+24*self.directory

    def control(self):
        return sealed(self)


def simulate(widths, transitions, arm, outer=None):
    header = dense.front.header(max(widths))
    work = Counter()
    fallback = {"turn": "bounded", "turn1": "drop1", "turn4": "safe4",
                "turn-index": "indexed", "turn-tight": "indexed"}
    sides = []
    for i, width in enumerate(widths):
        design = "turn" if i == outer else fallback.get(arm, arm)
        if design == "indexed":
            sides.append(Indexed(width, header, work))
        else:
            sides.append(Side(width, header, design, work))
    for op, d, rank, start, table, usable in transitions:
        old_capacity = sum(s.payload()[1] for s in sides)
        old, added = sides[d].change(op, rank)
        prior, control = map(sum, zip(*(s.control() for s in sides), strict=True))
        if arm.startswith("turn") and d == outer and op == 1:
            # At most one final opposite delivery may grow discovery. Release
            # before its capacity reservation if the previous ceiling would fail.
            work["park_checks"] += 1
            fee = (sum(s.payload()[1] for s in sides) if arm == "turn-tight" else control+336)
            if fee+usable > max(work["with_slots"], control+usable):
                sides[d].pages.pop()
                sides[d].limit = 0
                work["park_denied"] += 1
                work["page_releases"] += 1
        occupied, capacity = map(sum, zip(*(s.payload() for s in sides), strict=True))
        moving = old_capacity+added if added else 0
        transient = max(capacity, moving)
        ceiling = control+old*(24+header)
        if arm in ("bounded", "lazy", "drop1", "safe4", "indexed"):
            require(transient <= control, "unfunded growth")
            require(occupied <= prior, "extra live payload")
        dense.maximize(work, present=sum(s.a+s.c for s in sides),
                       active=sum(s.a for s in sides), closed=sum(s.c for s in sides),
                       occupied=occupied, capacity=capacity, transient=transient,
                       steady=capacity+usable, together=max(capacity+usable, moving+start),
                       boxed=prior, boxed_slots=control, boxed_growth=ceiling,
                       with_slots=control+usable, with_tables=prior+table, joined=occupied+table)
        if arm.startswith("turn"):
            for trial, limit in (("capacity", "boxed_slots"), ("steady", "with_slots"),
                                 ("transient", "boxed_slots"), ("together", "with_slots"),
                                 ("occupied", "boxed"),
                                 ("joined", "with_tables")):
                require(work[trial] <= work[limit], ("parked pressure", trial))
    return work


def bill_access(work, probes):
    total = sum(probes[key] for key in access.BINS)
    def side(kind, state):
        return sum(probes[f"{kind}_{d}_{state}"] for d in ("f", "r"))
    require(work["openings"] == side("visit", "absent") and work["ends"] <= probes["ends"]
            and work["retired"] == side("retire", "active")+side("retire", "closed"),
            "access histogram differs from cursor state")
    live = side("visit", "active")+work["openings"]+side("retire", "active")+work["live_swaps"]
    cold = sum(side(k, "closed") for k in ("visit", "test", "retire"))+work["closed_swaps"]
    swaps = work["live_swaps"]+work["closed_swaps"]
    work["status_reads"] = total
    work["four_lane_reads"] = total+sum(probes[key] for key in access.BINS if not key.endswith("active"))
    work["inverse_reads"] = swaps + work["descriptor_swaps"]
    work["coordinate_reads"] = 2*live
    work["page_reads"] = live
    work["closed_reads"] = cold
    work["pairs"] = probes["pairs"]
    work["events"] = probes["forward"]+probes["reverse"]
    work["checks"] = side("test", "absent")+side("test", "active")+side("test", "closed")


def audit(raw, registers):
    access.verify(registers)
    require(raw["inputs"] == dense.trace.inputs(), "changed transitions")
    history = json.loads(dense.terminal.trail.PACKET.read_bytes())
    visited = json.loads(access.pop.PACKET.read_bytes())
    boxes = json.loads(dense.terminal.PACKET.read_bytes())
    totals = {}
    for family in ("panels", "extras"):
        for label, lines in raw[family].items():
            control = dense.terminal.decode(boxes[family][label])
            setup = dense.terminal.trail.decode(history[family][label])
            usage = access.decode(registers[family][label])
            axes = access.pop.decode(visited[family][label])
            for line in lines:
                key, widths, events = dense.decode(line)
                mode, policy, star = key
                for arm in ARMS:
                    outer = 1 if policy == "Reverse" else 0 if axes[key]["left"] == widths[0] else None
                    item = simulate(widths, events, arm, outer if arm.startswith("turn") else None)
                    for name in ("ends", "boxed", "boxed_slots", "boxed_growth", "with_tables", "with_slots"):
                        require(item[name] == control[key][name], ("changed baseline", label, key, name))
                    bill_access(item, usage[key])
                    if arm in ("keep1", "drop1", "turn1", "indexed", "turn-index", "turn-tight"):
                        item["coordinate_reads"] = 0
                        require(not item["coordinate_writes"], "unexpected singleton coordinate")
                    for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                        k = view, policy, star
                        bill = dense.contrasts(item, setup[k])
                        for name in (family, family+"/"+policy):
                            totals.setdefault(name, {}).setdefault(arm, Counter()).update(bill)
    return totals


if __name__ == "__main__":
    data = audit(dense.trace.read(), json.loads(access.PACKET.read_bytes()))
    print(json.dumps(data, indent=2, sort_keys=True))
