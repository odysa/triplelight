"""Adversarial local complements and large packed witness alphabets."""
FAMILIES = {"alternation": 2, "sparse": 8, "rare": 64, "dyadic": 0}
PROFILE = {prefix + name: (n, period)
           for name, period in FAMILIES.items()
           for prefix, n in (("", 128), ("cap-", 1024), ("billion-", 32768))}
EXTRA = {name: ("mask", n, n) for name, (n, _) in PROFILE.items()}
EXTRA.update({"split33": ("overflow", 128, 128), "cap-split33": ("overflow", 1024, 1024)})
REPLAY = tuple(prefix + name for name in ("barrier", "split7", "dilute7", "alternating4")
               for prefix in ("", "cap-", "billion-"))


def edges(name):
    if EXTRA[name][0] == "overflow":
        n = EXTRA[name][1]
        for h in range(33):
            yield "x00000", f"h{h:02}"
        for i in range(n):
            yield f"s{i:05}", f"x{i:05}"
            if i:
                for h in range(33):
                    yield f"x{i:05}", f"h{h:02}"
            yield f"h{i*33//n:02}", f"y{i:05}"
            yield f"y{i:05}", f"t{i:05}"
        return
    n, period = PROFILE[name]
    # The rank witness a precedes every y. Its incoming dummy
    # predecessors delay the common first label h in reverse.
    for i in range(2*n + 1):
        yield f"d{i:05}", "a"
    yield "h", "a"
    for i in range(n):
        local = i % period == period-1 if period else i > 0 and (i & (i-1)) == 0
        yield f"s{i:05}", "h"
        yield "h" if local else "a", f"y{i:05}"
        yield f"y{i:05}", f"t{i:05}"
