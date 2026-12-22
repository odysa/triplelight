"""Status-bearing owner slots and shared sizing for the segmented alternatives."""

from . import role_dense as dense
from .role_costs import require


class Indexed:
    """One descriptor per present rank. Closing never moves another cursor."""

    def __init__(self, width, header, work):
        self.width, self.header, self.work = width, header, work
        self.forward = bytearray([255])*width
        self.inverse = bytearray(width)
        self.closed = bytearray(width)  # Simulate the tag in each descriptor.
        self.a = self.c = self.slots = self.directory = 0
        self.work["initial_map_writes"] += 2*width

    def resolve(self, rank):
        tag = self.forward[rank]
        if tag == 255 and self.a+self.c < 128:
            return None
        slot = tag % 128
        require(slot < self.a+self.c and self.inverse[slot] == rank and bool(self.closed[slot]) == (tag >= 128), "stale slot")
        return tag >= 128, slot

    def change(self, action, rank):
        state = self.resolve(rank)
        count = self.a+self.c
        if action == 0:
            require(state is None and count < self.width, "duplicate owner")
            overlap = reserve(self, count)
            self.forward[rank] = count
            self.inverse[count] = rank
            self.closed[count] = 0
            self.work["owner_writes"] += 2
            self.work["pages"] += 1
            self.work["page_slots"] += 1
            self.work["page_init_bytes"] += 336+self.header
            self.work["openings"] += 1
            self.work["opened_bytes"] += 336+self.header
            self.a += 1
            return overlap

        require(state is not None and action in (1, 2), "absent slot")
        closed, i = state
        if not closed:
            self.work["page_releases"] += 1
            self.a -= 1
        if action == 1:
            require(not closed, "slot already closed")
            self.c += 1
            self.forward[rank] = 128+i
            self.closed[i] = 1
            self.work["owner_writes"] += 1
            self.work["ends"] += 1
        else:
            self.c -= int(closed)
            if i != count-1:
                # The moved descriptor carries its own state as well as the
                # pointer or permanent bits. Its owner comes from the inverse.
                tail = self.inverse[count-1]
                self.inverse[i] = tail
                self.closed[i] = self.closed[count-1]
                self.forward[tail] = 128*self.closed[i]+i
                self.work["owner_writes"] += 2
                self.work["descriptor_swaps"] += 1
                self.work["moved_bytes"] += 24
            self.forward[rank] = 255
            self.work["owner_writes"] += 1
            self.work["retired"] += 1
        return 0, 0

    def payload(self):
        active = (336+self.header)*self.a
        return active+24*(self.a+self.c), active+24*self.directory

    def control(self):
        return sealed(self)


def reserve(side, descriptors):
    """Grow the directory before allocating the next page. Count moved live descriptors."""
    if side.a+side.c < side.slots:
        return 0, 0
    old = side.slots
    side.slots = dense.slots(old+1)
    target = min(side.width, side.slots)
    require(side.directory < target, "cannot grow a full directory")
    side.work["directories"] += 1
    side.work["descriptor_init"] += 24*target
    side.work["descriptor_moves"] += 24*descriptors
    side.directory = target
    return old, 24*target


def sealed(side):
    pair = 24+side.header
    return (side.a+side.c)*pair+336*side.a, side.slots*pair+336*side.a
