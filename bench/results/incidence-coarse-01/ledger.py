"""Recompute measured frame sizes and fixed-block length sensitivities."""

from collections import Counter
from dataclasses import dataclass

MIB = 1 << 20
RESERVE = 192 * MIB
LIMIT = 2560 * MIB
MODES = "FHI"
COMPONENTS = "axes prior_fixed descriptor hist_bytes walk samples main tail".split()


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def words(bits):
    return 8 * ((bits + 63) // 64)


def monotone_bits(count, maximum):
    """Length of the shorter sequence or its inverse, chosen by element count."""
    small, large = sorted((count, maximum))
    if small == 0:
        return 0
    shift = (large // small).bit_length() - 1
    return small * (shift + 1) + (large >> shift)


@dataclass(frozen=True)
class Layout:
    n: int
    g: int
    hot: int
    bits: int
    stride: int

    @property
    def blocks(self):
        return 1 + ((self.n - 1) >> self.bits)

    def validate(self, mode):
        require(1 <= self.g <= self.n < 1 << 32, "degree bounds")
        require(self.hot <= self.n - max(0, self.g - 3), "cold mass")
        require(self.hot * self.g >= self.n * min(self.g, 3), "hot mass")
        require(mode in tuple(MODES), "unknown mode")
        require(mode != "H" or self.g > 3, "empty cold alphabet")
        require(self.stride in (64, 128, 256, 512, 1024, 2048, 4096), "stride")
        require(mode == "I" or self.stride == 64, "forward stride")
        require(9 <= self.bits <= 19, "block width")
        require(self.blocks <= 1024 and (self.blocks > 1 or self.bits == 9), "blocks")

    def histogram(self, observed):
        gaps = self.blocks - 1
        upper = monotone_bits(self.n, self.g * gaps)
        if self.g > 3:
            hot = monotone_bits(self.hot, 3 * gaps)
            cold = monotone_bits(self.n - self.hot, (self.g - 3) * gaps)
            upper = min(upper, hot + cold)
        require(self.g * monotone_bits(1, gaps) <= observed <= upper, "histogram bounds")
        return words(upper)

    def fields(self, mode, stride):
        groups = (self.g - 1) // stride
        if mode == "I":
            samples = words((self.bits + 1) * groups * self.blocks)
            main = words(self.n * self.bits)
            tail = 0
        elif mode == "F":
            samples = tail = 0
            main = words(self.n * (self.g - 1).bit_length())
        else:
            require(mode == "H" and self.g > 3, "H requires a cold alphabet")
            samples = words(32 * (self.blocks - 1))
            main = words(2 * self.n)
            tail = words((self.n - self.hot) * (self.g - 4).bit_length())
        return dict(walk=8 * groups, samples=samples, main=main, tail=tail)

    def options(self, fixed, stride):
        costs = {}
        for mode in MODES:
            if mode == "H" and self.g <= 3:
                continue
            lane = stride if mode == "I" else 64
            costs[mode] = fixed + sum(self.fields(mode, lane).values())
        return costs

    def widest(self):
        stride = self.stride
        while stride < 4096 and stride < self.g:
            stride *= 2
        return stride


def reconcile(plan, record, previous):
    """Enforce the three ledgers for one predicate."""
    require(all(plan[k] == record[k] for k in "i p n mode b R".split()), "plan identity")
    require(all(plan[k] == previous[k] for k in "i p n g axes hot".split()), "frame identity")
    shape = Layout(plan["n"], plan["g"], plan["hot"], plan["b"], plan["R"])
    mode = plan["mode"]
    shape.validate(mode)
    axes = plan["axes"]
    base = 128 + axes
    original = previous["original"]
    require(original == base + previous["fwd"] + previous["inv"] == plan["source"], "SEG")
    candidate = base + previous["wire"]
    require(min(candidate, original) == previous["output"], "HELD")
    gate = "adopt" if candidate < original else "tie" if candidate == original else "loss"
    require(gate == previous["decision"], "HELD decision")
    cap = shape.histogram(record["hist_bits"])
    require(cap == plan["hist_max"], "histogram envelope")
    parts = dict(axes=axes, prior_fixed=128, descriptor=64, hist_bytes=words(record["hist_bits"]))
    parts.update(shape.fields(mode, shape.stride))
    for k in ("hist_bytes", "walk", "samples", "main", "tail"):
        require(parts[k] == record[k], "component " + k)
    require(parts["walk"] + parts["samples"] == plan["anchors"], "anchors")
    require(parts["main"] + parts["tail"] == plan["residual"], "residual")
    require(sum(parts.values()) == record["actual"], "frame bytes")
    require(record["actual"] + cap - parts["hist_bytes"] == plan["frame_max"], "frame limit")
    require(record["charged"] == RESERVE + original <= LIMIT, "pack charge")
    require(plan["frame_max"] + 4 * (shape.n + shape.g) + RESERVE <= LIMIT, "audit charge")
    return shape, parts


def compared(prefix, current, earlier, count):
    diff = earlier - current
    return {
        prefix + "_B": earlier,
        prefix + "_smaller": int(diff > 0),
        prefix + "_tied": int(diff == 0),
        prefix + "_larger": int(diff < 0),
        prefix + "_rows_larger": count if diff < 0 else 0,
        prefix + "_gross_saved_B": max(diff, 0),
        prefix + "_gross_added_B": max(-diff, 0),
    }


def tabulate(rows):
    first = rows[0]
    lines = ["\t".join(first)]
    for row in rows:
        require(row.keys() == first.keys(), "output columns")
        lines.append("\t".join(str(row[k]) for k in first))
    return ("\n".join(lines) + "\n").encode("ascii")


def alternatives(shape, parts, actual):
    """Length sensitivity, retaining the registered block size in every case."""
    base = parts["axes"] + 192 + parts["hist_bytes"]
    recorded = shape.options(base, shape.stride)
    wide = shape.options(base, shape.widest())
    narrow = shape.options(base, 64)
    yield "recorded", actual
    yield "H_else_F", recorded.get("H", recorded["F"])
    for allowed in ("F", "I", "FH", "FI", "HI", "FHI"):
        yield allowed, min(cost for key, cost in recorded.items() if key in allowed)
    yield "I_wide", wide["I"]
    yield "FHI_wide", min(wide.values())
    yield "I_64", narrow["I"]
    yield "FHI_64", min(narrow.values())


def stride_row(plan, shape, parts):
    if plan["mode"] != "I":
        return None
    lane = shape.widest()
    wide = shape.fields("I", lane)
    saved = parts["walk"] + parts["samples"] - wide["walk"] - wide["samples"]
    require(saved >= 0, "stride monotonicity")
    if not saved:
        return None
    return dict(
        i=plan["i"],
        p=plan["p"],
        n=shape.n,
        g=shape.g,
        b=shape.bits,
        q=shape.blocks,
        before_R=shape.stride,
        after_R=lane,
        before_walk_B=parts["walk"],
        before_samples_B=parts["samples"],
        after_walk_B=wide["walk"],
        after_samples_B=wide["samples"],
        saved_B=saved,
    )


def report(rows, sizes):
    """One pass over aligned inputs. Byte deltas exclude identical directory costs."""
    parts = Counter()
    totals = {k: Counter() for k in MODES}
    variants = {}
    strides = []
    encoder = decoder = count = triples = ceiling = last = 0
    for plan, receipt, prior in rows:
        require(plan["i"] == count and last < plan["p"] < 1 << 64, "predicate sequence")
        last = plan["p"]
        shape, fields = reconcile(plan, receipt, prior)
        mode, n, size = plan["mode"], shape.n, receipt["actual"]
        count += 1
        triples += n
        parts.update(fields)
        ceiling += plan["frame_max"]
        extra = 4 * (n + shape.g) + RESERVE
        encoder = max(encoder, receipt["charged"])
        decoder = max(decoder, size + extra)
        target = totals[mode]
        target.update(frames=1, triples=n, bytes=size, hist_slack_B=plan["frame_max"] - size)
        target.update(fields)
        target.update(compared("SEG", size, plan["source"], n))
        target.update(compared("HELD", size, prior["output"], n))

        for name, projected in alternatives(shape, fields, size):
            v = variants.setdefault(name, Counter())
            v.update(
                frame_B=projected,
                smaller=int(projected < size),
                tied=int(projected == size),
                larger=int(projected > size),
                over_audit_limit=int(projected + extra > LIMIT),
            )
        stride = stride_row(plan, shape, fields)
        if stride:
            strides.append(stride)

    directory = 32 * (count + 1)
    parts["directory"] = directory
    image = sum(parts.values())
    require(image == sizes["coarse"], "image byte conservation")
    require(ceiling + directory == 4 * triples, "fixed four-byte budget")
    modes = {}
    for mode, row in totals.items():
        require(row["bytes"] == sum(row[k] for k in COMPONENTS), "mode conservation")
        modes[mode] = {k: row[k] for k in ("frames", "triples", "bytes")}
    all_frames = {k: sum(row[k] for row in totals.values()) for k in totals["F"]}
    require(all_frames["bytes"] + directory == image, "frame sum")
    require(all_frames["hist_slack_B"] == 4 * triples - image, "ceiling slack")
    for earlier in ("SEG", "HELD"):
        require(all_frames[earlier + "_B"] + directory == sizes[earlier], earlier + " size")
        diff = all_frames[earlier + "_gross_saved_B"] - all_frames[earlier + "_gross_added_B"]
        require(diff == sizes[earlier] - image, "gross to net")
    stats = dict(
        bytes=image,
        components=parts,
        modes=modes,
        charge_pack=encoder,
        charge_audit=decoder,
        triples=triples,
        frames=count,
    )
    mode_table = [dict(mode=mode, **row) for mode, row in totals.items()]
    mode_table.append(dict(mode="all", **all_frames))
    return stats, {
        "modes": tabulate(mode_table),
        "layouts": tabulate(
            [
                dict(
                    layout=layout,
                    numeric_B=size,
                    triples=triples,
                    B_per_triple=f"{size / triples:.6f}",
                    minus_coarse_B=size - image,
                    saved_percent=f"{100 * (size - image) / size:.6f}",
                )
                for layout, size in sizes.items()
            ]
        ),
        **sensitivity(variants, strides, sizes, directory, triples),
    }


def sensitivity(variants, strides, sizes, directory, triples):
    image, pos = sizes["coarse"], sizes["POS"]
    strides.sort(key=lambda row: (-row["saved_B"], row["i"]))
    require(len(strides) >= 2, "stride variants")
    one, two = strides[:2]
    require(image - one["saved_B"] >= pos, "single-frame threshold")
    pair = image - one["saved_B"] - two["saved_B"]
    require(pair < pos, "two-frame threshold")
    variants["two_I"] = dict(
        frame_B=pair - directory,
        smaller=2,
        tied=variants["recorded"]["tied"] - 2,
        larger=0,
        over_audit_limit=0,
    )
    rows = []
    for name, counts in variants.items():
        size = counts["frame_B"] + directory
        require(
            sum(counts[k] for k in ("smaller", "tied", "larger")) == variants["recorded"]["tied"],
            "variant count",
        )
        rows.append(
            dict(
                policy=name,
                bytes=size,
                B_per_triple=f"{size / triples:.6f}",
                minus_recorded_B=size - image,
                minus_POS_B=size - pos,
                minus_budget_B=size - 4 * triples,
                smaller=counts["smaller"],
                tied=counts["tied"],
                larger=counts["larger"],
                over_audit_limit=counts["over_audit_limit"],
            )
        )
    require(variants["FHI"]["tied"] == variants["recorded"]["tied"], "fixed-stride optimum")
    return {"ablation": tabulate(rows), "strides": tabulate(strides)}
