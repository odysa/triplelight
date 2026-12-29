"""Static 64-bit reservation model for the synthetic two-answer bridge fixture."""

MIB = 1 << 20
ROW = 24 + 8
PAIR = 2 * (56 + 16)  # two arm records and two stateless Graph probes


def ceil(n, width):
    return (n + width - 1) // width


def bitmap(n):
    total = 0
    while n:
        n = ceil(n, 64)
        total += 8 * n
        if n == 1:
            break
    return total


def stacks(method, capacity, used):
    if method == "K":
        return 14 * capacity
    return (2 * bitmap(capacity) + 24 * ceil(capacity, 512)
            + 8 * min(capacity, 512 * ceil(used, 512)))


def bridge(method, n, linked, limit=MIB, rows=2):
    blocks = ceil(n, 129)
    directory = 40 * (1 << (blocks - 1).bit_length())
    fill = ROW + 2 * PAIR + directory + directory // 2
    base = ROW + PAIR + directory
    fixed = base + 2 * bitmap(n) + (2 if method == "K" else 4) * ceil(n, 64)
    # Two loops on different ranks. The optional bridge takes the
    # first loop's vertex into the ascending chain to the second loop.
    depth = n if linked else n - 1
    cap = min(n, 65535) if method == "K" else n
    while cap and fixed + stacks(method, cap, cap) > limit:
        cap -= 1
    search = fixed + stacks(method, cap, min(depth, cap))
    output = base + bitmap(n) + rows * ROW
    if fill > limit:
        return "fill", fill
    if depth > cap:
        return "stack", search
    if output > limit:
        return "output", output
    return "accepted", max(fill, search, output)


def main():
    for n, peak in ((65535, 585416), (65536, 585424)):
        for linked in (False, True):
            k = "stack" if linked and n == 65536 else "accepted"
            if bridge("K", n, linked) != (k, 956850):
                raise ValueError("K budget or sentinel")
            if bridge("G", n, linked) != ("accepted", peak):
                raise ValueError("G budget")
        if bridge("G", n, True, peak - 1)[0] != "stack":
            raise ValueError("one-byte short")
        if bridge("G", n, True, peak) != ("accepted", peak):
            raise ValueError("exact inclusive limit")
    # Same number of contiguous candidates, all returning on the ring.
    if bridge("G", 65536, True, rows=65536) != ("output", 2126136):
        raise ValueError("separate row admission")
    print("Checked 64-bit bridge reservation predictions and the oversized output control.")


if __name__ == "__main__":
    main()
