"""Compare the same rank arrivals with one packed byte or one byte and one nibble."""

from collections import Counter
import json

from . import role_nibbles as model, role_payment_profile as original
from .role_costs import require

KINDS = model.previous.prior.previous.KIND
FALLBACK = model.FALLBACK
FEES = model.previous.CATEGORIES


def unpack(line):
    parts = iter(map(int, line.split()))
    for code, *charges, copies in zip(*(parts,) * (2 + len(FALLBACK)), strict=True):
        fee = code >> 8 & 7
        prior, sub = code & 7, code >> 6 & 3
        high, fine = code >> 11 & 7, code >> 14 & 7
        reads, s = code >> 17 & 3, code >> 19
        require(0 <= s <= 58 and copies > 0 and min(charges) >= 0, "invalid count or shift")
        require(not (code & 56) and 0 <= fee < len(FEES), "unregistered bit class")
        if prior in (1, 7):
            require(1 <= fee <= 4 and charges[0] + charges[1] > 0, "missing fallback")
        else:
            require(not any(charges), "unexpected scalar fallback")
        if prior < 2:
            require(not code >> 11, "extension on bypass")
            high = fine = prior
        else:
            require(high >= 2 and fine >= 2, "bypassed eligible key")
            require((reads == 0) == (high == 2 or s <= 1) and reads <= 2, "conditional metadata")
            for a, b in ((prior, high), (high, fine)):
                require(a == 7 or b == a or (b == 2 and a in (3, 5)), "nonnested bucket")
        old = charges[0] + charges[1] + int(sub == 3)
        if 3 <= prior <= 6:
            require(sub > 0 and fee in (5, 6), "invalid singleton subdivision")
        else:
            require(sub == 0, "unexpected singleton subdivision")
        require(s > 0 or prior not in (3, 5, 7), "collision at unit bucket width")
        yield high, fine, reads, s, old, FEES[fee], charges, copies


def charge(kind, s, width, phase, charges):
    """Paid scalar tests, the counterfactual without exact resolution, and payment classes."""
    work = Counter({KINDS[kind]: 1})
    if kind in (1, 7):
        work[phase] += 1
        work.update(dict(zip(FALLBACK, charges, strict=True)))
    elif kind == 2:
        work["filtered_miss"] += 1
    elif kind:
        hit = kind in (4, 6)
        edge = kind <= 4
        work[("boundary" if hit else "filtered_miss") if edge else "interior"] += 1
        if s <= width:
            require(hit, "false exact resolution")
            work["resolved"] += 1
            work["edge_resolved" if edge else "middle_resolved"] += 1
        else:
            work["comparisons" if edge else "probes"] += 1
            work["exact"] += int(hit and not edge)
    work["tests"] = work["comparisons"] + work["probes"]
    work["retained_scalar"] = work["tests"] + work["resolved"]
    return work


def measure(line):
    bill = Counter()
    arms = ("byte", "precision")
    for high, fine, reads, s, old, fee, detail, copies in unpack(line):
        first = charge(high, s, 1, fee, detail)
        second = charge(fine, s, 5, fee, detail)
        require(second["tests"] <= min(old, first["tests"]), "per-arrival regression")
        require(second["retained_scalar"] <= first["retained_scalar"], "additional comparison")
        bill.update(original=old * copies, calls=copies)
        if fee in ("high_only", "uses_low") and s == 0:
            bill["initial_shift_zero_hits"] += copies
        bill["reads_" + str(reads)] += copies
        if high >= 2:
            bill["filtered"] += copies
            bill["shift_" + str(min(6, s))] += copies
        if high == 7 and fine != 7:
            bill["simplified"] += copies
        for label, cost in zip(arms, (first, second), strict=True):
            for field, value in cost.items():
                bill[label + "_" + field] += copies * value
    bill["extra_bytes"] = 4 * (bill["reads_1"] + 2 * bill["reads_2"])
    bill["full_low_bytes"] = 8 * (bill["reads_1"] + bill["reads_2"])
    bill["shift_bytes"] = 4 * bill["filtered"]
    for label in arms:
        diff = bill[label + "_tests"] - bill["original"]
        billed = 8 * diff + (bill["extra_bytes"] if label == "precision" else 0) - bill["shift_bytes"]
        bill[label + ("_worse" if diff > 0 else "_lower" if diff < 0 else "_same")] = 1
        bill[
            label + ("_billed_worse" if billed > 0 else "_billed_lower" if billed < 0 else "_billed_same")
        ] = 1
        bill[label + "_saved_payload"] = -billed
        extra = bill["extra_bytes"] if label == "precision" else 0
        aged = 8 * diff + extra
        bill[
            label + ("_no_shift_worse" if aged > 0 else "_no_shift_lower" if aged < 0 else "_no_shift_same")
        ] = 1
        bill[label + "_no_shift_saved"] = -aged
        bill[label + "_descriptor_bytes"] = 48 if label == "byte" else 64
    bill["n"] = 1
    return bill


def prices():
    profile = model.payload()
    previous = {
        (family, name, key): (stats, credit) for family, name, key, stats, credit in original.prices()
    }
    tape = json.loads(model.masks.calls.threshold.PACKET.read_bytes())
    for family in ("panels", "extras"):
        for label, lines in profile[family].items():
            for line, source in zip(lines, tape[family][label], strict=True):
                view, policy, star, *_ = source.split()
                work = measure(line)
                for mode in ("Marks", "Stream") if view == "Marks" else (view,):
                    token = family, label, (mode, policy, int(star))
                    old, credit = previous.pop(token)
                    require(
                        old["tests"] == work["original"]
                        and old["filtered"] == work["filtered"]
                        and old["calls"] == work["calls"],
                        "changed parent profile",
                    )
                    for version in ("byte", "precision"):
                        require(work[version + "_boundary"] == credit["boundary"], "unexpected boundary")
                        require(
                            work[version + "_long_axis"] == old["long_axis"]
                            and work[version + "_empty"] == old["empty"],
                            "changed bypass",
                        )
                        total = sum(work[version + "_" + k] for k in original.PHASES)
                        require(total == work["calls"], "missing payment classes")
                    old_reads = 4 * credit["uses_low"]
                    with_low = work["precision_saved_payload"] + old_reads
                    with_register = work["precision_no_shift_saved"] + old_reads
                    if with_register < 0:
                        change = "conditional_worse"
                    elif with_register > 0:
                        change = "conditional_lower"
                    else:
                        change = "conditional_same"
                    yield (
                        family,
                        label,
                        token[-1],
                        work
                        | {
                            "initial": old["original"],
                            "initial_shift_zero_tests": old["original"] - work["initial_shift_zero_hits"],
                            "versus_conditional": with_low,
                            "versus_conditional_register": with_register,
                            change: 1,
                        },
                    )
    require(not previous, "missing projections")


def report():
    groups = {}
    for family, _, (_, policy, _), work in prices():
        for label in (family, family + "/" + policy):
            groups.setdefault(label, Counter()).update(work)
    return dict(inputs=model.RAW, groups=groups)


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
