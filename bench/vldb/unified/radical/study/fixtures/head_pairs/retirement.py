"""Independent checks on serial discovery, aliasing and clock order."""

import admission
import audit


def upper(heads, left, right, schedule, trace):
    if schedule not in ("forward", "reverse"):
        raise ValueError("requires one passive side")
    base = admission.upper(heads, left, right, schedule, trace)
    active = left if schedule == "forward" else right
    k = active.classes
    if not k:
        return base
    arena = admission.positions(heads) + admission.discovery(heads, trace)
    kept = admission.discovery(heads, trace) - admission.discovery(heads, False)
    # Each active signature can keep one compacted ancestor forest,
    # even if all eligible steps survive. The active bank becomes one
    # stack-resident cursor and one reusable high-water arena.
    return base - admission.growth(k, 512) - (k - 1) * arena + k * kept


def ancestry(row, backward):
    """Intervals certified by the ordered raw witnesses alone.

    A fixed active class and head have a single path of bridge IDs.
    Conversely, a fixed oriented edge determines the unique head
    containing it, since crossing descriptors partition the triples.
    The first observation supplies a lower bound on nonseed heads.
    The second supplies a separate upper bound.
    """
    visible, owned = {}, {}
    for i, j, *path in row.get("path", []):
        if backward:
            path.reverse()
        block = next(
            r for r in row["rectangle"] if r[0] <= i < r[1] and r[2] <= j < r[3]
        )
        active = block[2 if backward else 0]
        for depth in range(1, len(path) - 1):
            visible.setdefault(active, set()).add(tuple(path[1 : depth + 1]))
            owned.setdefault(active, set()).add((path[depth], path[depth + 1]))

    def nodes(groups):
        return sum(map(len, groups.values()))

    def pages(groups):
        return sum(1 + len(keys) // 256 for keys in groups.values())

    return nodes(visible), nodes(owned), len(visible), pages(visible), pages(owned)


def memory(packet, row, backward):
    names = ("right", "left") if backward else ("left", "right")
    active, passive = (row[k] for k in names)
    traced = "proof" in row
    r, bill = row["retire"], row["paging"]
    low, high, roots, first_page, last_page = ancestry(row, backward)
    hits = row["result"]["rectangles"] if traced else 0
    if (
        r["backward"] != int(backward)
        or not (0 < r["longest"] <= min(row["open"]["heads"], active["reached"]))
        or r["longest"] * active["classes"] < active["reached"]
        or r["cleared"] > active["reached"]
        or not low <= r["links"] <= high
        or r["roots"] != roots
        or r["probes"] != hits + r["links"]
        or r["links"] + r["roots"] > active["reached"]
        or passive["seeded"] != passive["reached"]
    ):
        raise ValueError("invalid lifetime or ancestor accounting")
    if traced:
        queues, fraction = divmod(3072 * bill["pages"] - bill["page_bytes"], 1024)
        forests = bill["pages"] - 2 * queues
        if fraction or not first_page <= forests <= last_page:
            raise ValueError("invalid forest page count")
    else:
        queues = bill["pages"]
        if bill["page_bytes"] != 2048 * queues:
            raise ValueError("scalar stored witnesses")
    slots = r["longest"] + passive["reached"]
    if not slots <= 256 * queues <= slots + 255 * (1 + passive["classes"]):
        raise ValueError("missing queue storage")
    width = 20 if traced else 8
    paths = r["links"] + roots
    occupied = slots * width + paths * 12
    slack = (passive["classes"] + 1) * 255 * width + roots * 255 * 12
    longest = max((len(p) - 2 for p in row.get("path", [])), default=0)
    axis = [
        admission.Axis(len(packet[k]), row[k]["classes"], row[k]["seeded"])
        for k in ("left", "right")
    ]
    if any(row[k]["classes"] != row[k]["distinct"] for k in ("left", "right")):
        raise ValueError("these fixed requests need unique class signatures")
    bound = upper(
        row["open"]["heads"], *axis, "reverse" if backward else "forward", traced
    )
    if (
        bill["fixed"] != 65536
        or bill["margin"] != 64 * bill["allocations"]
        or not bill["allocations"] >= bill["pages"] > 0
        or bill["inputs"] != 16 * (len(packet["left"]) + len(packet["right"]))
        or bill["output"] != 8 * longest
        or row.get("proof", {}).get("buffer", 0) != bill["output"]
        or bill["populated"] != occupied
        or not 0 <= bill["page_bytes"] - occupied <= slack
        or bill["requested"]
        < sum(bill[k] for k in ("superseded", "inputs", "output", "page_bytes"))
        or sum(bill[k] for k in ("requested", "fixed", "margin"))
        != row["result"]["reserved"]
        or not row["result"]["reserved"] <= bound <= audit.LIMIT
    ):
        raise ValueError("unpaid workspace")
    # All visits and all exported nodes pay one append, every page pays
    # initialization plus its pointer, and aliases and clears are writes.
    floor = (
        (1 + int(traced)) * (active["reached"] + passive["reached"])
        + paths
        + r["links"]
        + r["cleared"]
        + 257 * bill["pages"]
    )
    if row["work"]["buffered"] < floor:
        raise ValueError("missing initialization or reset writes")


def replay(old, row, backward):
    allowed = {"paging", "meter", "left_units", "right_units", "retire"}
    if set(row) - set(old) - allowed:
        raise ValueError("unregistered fields")
    for key, before in old.items():
        after = row[key]
        if key == "paging":
            continue
        if key == "proof":
            after = {**after, "buffer": before["buffer"], "vectors": before["vectors"]}
        elif key == "result":
            after = {**after, "reserved": before["reserved"]}
        elif key == "work":
            extra = row["result"]["rectangles"] if backward and "proof" in row else 0
            after = {
                **after,
                "buffered": before["buffered"],
                "sorted": after["sorted"] - extra,
            }
        elif key == "cache" and backward:
            after = {**after, "small": before["small"], "large": before["large"]}
        if after != before:
            raise ValueError(f"changed encounter, packed charge or chain {key}")
