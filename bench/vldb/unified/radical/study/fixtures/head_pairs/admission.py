"""Conservative query admission for the paged, five-schedule search.

All arguments available before the first head expansion, after grouping.
Incoming header widths are upper bounds for the 64-bit research build.
No graph lookups or timing data needed.
"""

from dataclasses import dataclass

SCHEDULES = ("forward", "reverse", "paired", "credit", "sliced")


def request(n):
    return n + 64 * int(n > 0)


def growth(n, width):
    if not n:
        return 0
    requests = max(1, (n - 1).bit_length())
    return width * (2 * (1 << requests) - 2) + requests * 64


def positions(heads):
    upper = (heads + 16383) // 16384
    pages = (heads + 127) // 128
    return request(24 * upper) + upper * request(128 * 24) + pages * request(128 * 8)


def discovery(length, trace):
    blocks = (length + 255) // 256
    cost = blocks * request(2048) + growth(blocks, 8)
    if trace:
        cost += blocks * request(3072) + growth(blocks, 8)
    return cost


@dataclass(frozen=True)
class Axis:
    inputs: int
    classes: int
    signature_slots: int

    def subtotal(self, heads, trace, active, sliced):
        k = self.classes
        fixed = (
            request(16 * self.inputs)
            + growth(self.inputs, 16)
            + growth(k, 64)
            + growth(self.signature_slots, 8)
            + growth(k, 512)
            + (growth(k, 64) if trace else 0)
        )
        if active:
            per = positions(heads) + discovery(heads, trace)
            if sliced:
                per += request(512)
        else:
            per = discovery(min(self.signature_slots, heads), trace)
        return fixed + k * per


def upper(heads, left, right, policy, trace):
    if not 0 <= heads < 1 << 32 or policy not in SCHEDULES:
        raise ValueError("unsupported plan")
    if any(
        not 0 <= a.classes <= a.inputs or a.signature_slots < 0 for a in (left, right)
    ):
        raise ValueError("invalid grouped signatures")
    cost = 65536
    cost += left.subtotal(heads, trace, policy != "reverse", policy == "sliced")
    cost += right.subtotal(heads, trace, policy != "forward", policy == "sliced")
    if trace:
        cost += growth(left.classes * right.classes, 128) + request((heads + 1) * 8)
    return cost


if __name__ == "__main__":
    # Pre-expansion metadata already known from the original panel.
    # No adjacent equal signatures, so signature slots equal the seeds.
    for s in SCHEDULES:
        charges = [
            upper(530219, Axis(17, 16, 32), Axis(17, 16, 19231), s, mode)
            for mode in (False, True)
        ]
        print(s, *charges, *(n <= 256 << 20 for n in charges))
