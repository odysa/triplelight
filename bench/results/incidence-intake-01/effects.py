"""Fixed-order paired differences. No pooled value when a required observation is absent."""
from decimal import Decimal, localcontext
from fractions import Fraction as Q

import facts as f

CELLS = (("seg", "file"), ("seg", "pipe"), ("held", "file"), ("held", "pipe"))
SIMPLE = {
    "pipe_minus_file_at_seg": (0, 1),
    "pipe_minus_file_at_held": (2, 3),
    "held_minus_seg_at_file": (0, 2),
    "held_minus_seg_at_pipe": (1, 3),
    "held_pipe_minus_seg_file": (0, 3),
}
# Cell coefficients in the order above. Main effects average two simple
# differences. The interaction is an unscaled difference of differences.
EFFECTS = {name: (tuple(int(i == b)-int(i == a) for i in range(4)), 1)
           for name, (a, b) in SIMPLE.items()}
EFFECTS.update(transport=((-1, 1, -1, 1), 2), writer=((-1, -1, 1, 1), 2),
               interaction=((1, -1, -1, 1), 1))
METRICS = ["wall_ns", "rows_per_s", "logged_cpu_ns", "peak_group_rss_B", "image_B"]+[
    name+unit for unit in f.UNITS for name in ("pair_", "peak_", "end_", "peak_scratch_",
                                              "end_scratch_", "peak_staged_", "peak_transient_")]
BLOCKS = ("first", "reverse", "mean")
NS = 1_000_000_000


def display(x, digits=6):
    if x is None:
        return "NA"
    r = Q(x)
    with localcontext() as ctx:
        ctx.prec = 70
        return format(Decimal(r.numerator)/r.denominator, f".{digits}f")


def as_tsv(header, rows):
    def line(items):
        items = ["NA" if x is None else str(x) for x in items]
        f.need(len(items) == len(header) and all(not set(x) & set("\t\r\n") for x in items), "table row")
        return "\t".join(items)+"\n"
    return (line(header)+"".join(line(row) for row in rows)).encode("ascii")


def slot(cell, block):
    i = f.ORDER.index(CELLS[cell])
    return i if block == "first" else 7-i


def weights(name, block):
    numerators, denominator = EFFECTS[name]
    selection = BLOCKS[:2] if block == "mean" else (block,)
    return {slot(i, side): Q(k, denominator*len(selection))
            for side in selection for i, k in enumerate(numerators) if k}


def value(record, metric):
    if record is None:
        return None
    m = record["metrics"]
    return Q(f.N*NS, m["wall_ns"]) if metric == "rows_per_s" else Q(m[metric])


def difference(records, metric, name, block):
    terms = weights(name, block)
    if any(records[i] is None for i in terms):
        return None
    return sum(c*value(records[i], metric) for i, c in terms.items())


def signed(x):
    return "NA" if x is None else ("positive" if x > 0 else "negative" if x < 0 else "tie")


def delta(a, b):
    return None if a is None or b is None else b-a


def scenarios(records, name, block):
    d = difference(records, "wall_ns", name, block)
    w = weights(name, block)
    zero = w.get(0, Q(0))
    if d is None:
        return [block, name, zero]+[None]*6
    shift = zero*1_300_000_000
    radius = sum(map(abs, w.values()))*500_000_000
    crossing = d/zero if zero and d/zero >= 0 else None
    return [block, name, zero, d, d-shift, d-radius, d+radius, crossing,
            int(min(d, d-shift, d-radius) <= 0 <= max(d, d-shift, d+radius))]


def tables(records):
    pairs, contrasts, sensitivity, repeat = [], [], [], []
    for block in BLOCKS:
        for name in EFFECTS:
            coeff = weights(name, block)
            sensitivity.append(scenarios(records, name, block))
            expression = ",".join(f"{s}={coeff[s]}" for s in sorted(coeff))
            missing = ",".join(str(s) for s in sorted(coeff) if records[s] is None) or "-"
            for metric in METRICS:
                d = difference(records, metric, name, block)
                contrasts.append([block, name, metric, expression, missing, d, display(d), signed(d)])
                if block != "mean" and name in SIMPLE:
                    old, new = (slot(i, block) for i in SIMPLE[name])
                    a, b = value(records[old], metric), value(records[new], metric)
                    f.need(d == delta(a, b), "paired contrast")
                    percent = None if d is None or not a else 100*d/a
                    outcome = None
                    if d is not None:
                        lower = metric != "rows_per_s"
                        outcome = "tie" if d == 0 else ("loss" if (d > 0) == lower else "gain")
                    pairs.append([block, name, metric, old, new, a, b, d, display(d), display(percent), outcome])
    for slot_id, (writer, mode) in enumerate(f.ORDER):
        for metric in METRICS:
            a, b = (value(records[i], metric) for i in (slot_id, 7-slot_id))
            repeat.append([writer, mode, metric, slot_id, 7-slot_id, a, b, delta(a, b)])
    return {
        "pairs.tsv": as_tsv(("block contrast metric base_slot alternative_slot base_exact "
                             "alternative_exact delta_exact delta_decimal pct_of_base outcome").split(), pairs),
        "effects.tsv": as_tsv(("block contrast metric slot_weights excluded_required_slots delta_exact "
                               "delta_decimal sign").split(), contrasts),
        "repeat.tsv": as_tsv(("writer transport metric first_slot reverse_slot first_exact "
                              "reverse_exact reverse_minus_first").split(), repeat),
        "sensitivity.tsv": as_tsv(("block contrast slot0_weight wall_delta_ns scenario_slot0_ns "
                                   "scenario_low_ns scenario_high_ns slot0_tie_cost_ns "
                                   "zero_reachable").split(), sensitivity),
    }
