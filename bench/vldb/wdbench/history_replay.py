"""Recover legal history gates, opportunities, and all paired outcomes from anonymous counters."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from audit_pack import require, same, uint
from cache_replay import ROOT, read
from causal import Step
from causal_replay import BASIS, FILE as CONTROL, SHA256 as ANCHOR, paired, replay as prior, report
from causal_study import POLICIES
from history_limits import decode, opportunity, potential, sightings, witness
from history_study import GATES, PROTOCOL, WINDOWS
from placement import CEILING
from prepare import digest
from source_fences import MASK_HEADER
from source_screen import signature


FILE = ROOT/"history.json.gz"
SHA256 = "67ff921ff0ff1185101109645965f86ea8275eddba05986d21d70e7790882f7e"


def transitions(trace, keys, widths, enabled, empty, absolute, debit, policy):
    """Validate eligibility, resident identity, per-frame volume limits and both budgets."""
    paid = policy._replace(ceiling=policy.ceiling-debit)
    result = report(paid, empty, trace)
    owner = None
    peak = change = 0
    for record, k, width, gate, interval in zip(trace, keys, widths, enabled, absolute, strict=True):
        step = Step(*record)
        require(gate or step.tested == step.offer == 0, "searched before gate")
        require(step.offer <= width and step.overlap <= width
                and (not step.overlap or owner == k), "inconsistent source bytes")
        if step.action == "fill":
            owner = k
        if step.action == "idle":
            owner = None
        change += step.reads-interval[0]
        peak = max(peak,change)
    result["peak"] += debit
    result["occupied"] += len(trace)*debit
    require(result["peak"] <= policy.ceiling, "history double use")
    return dict(result, absolute_excess=change, absolute_peak=peak)


def signs(rows, control):
    out = {}
    for key in ("calls", "copied", "saved", "net", "tested", "hits"):
        same_count = lower = higher = 0
        for x, y in zip(rows, control, strict=True):
            if x[key] == y[key]:
                same_count += 1
            elif x[key] < y[key]:
                lower += 1
            else:
                higher += 1
        out[key] = dict(lower=lower, equal=same_count, higher=higher)
    return out


def strict(row):
    return not row["absolute_peak"] and row["absolute_excess"] < 0 and row["saved"] > 0


def eligible(row):
    return strict(row) and row["net"] > 0


def panel(size, layers, catalogue, keys, widths, empty_control, original):
    debit = 8*(size+1)
    require(layers["debit"] == debit and layers["comparisons"] == size*len(keys), "wrong history")
    seen = sightings(keys,size)
    require(layers["seen"] == seen and all(uint(n) for n in seen), "invalid prior sightings")
    for lo in layers["empty"]:
        paired(lo)
    outputs = []
    for gate,tags in zip(GATES,layers["traces"],strict=True):
        allowed = [n >= gate for n in seen]
        scope = potential(keys,allowed)
        bounds, arms = {}, []
        for p,tag in zip(POLICIES,tags,strict=True):
            if p.ceiling not in bounds:
                bounds[p.ceiling] = opportunity(keys,widths,allowed,p.ceiling-debit-MASK_HEADER)
            limit = bounds[p.ceiling]
            stats = transitions(catalogue[tag], keys, widths, allowed, layers["empty"],
                                empty_control, debit, p)
            require(stats["hits"] <= scope["max_hits"] and stats["saved"] <= limit["saved"]
                    and stats["net"] <= limit["net"], "exceeded opportunity")
            arms.append(dict(policy=p, trace=tag, **stats))
        wins = [r for r in arms if eligible(r)]
        outputs.append(dict(gate=gate, scope=scope, bounds=bounds, arms=arms,
                            unchanged_baseline=layers["empty"] == empty_control,
                            above_baseline=sum(bool(r["absolute_peak"]) for r in arms),
                            strict=sum(map(strict,arms)), zero_hits=sum(not r["hits"] for r in arms),
                            strict_net=len(wins), signs_original=signs(arms, original),
                            signs_matched=signs(arms,outputs[0]["arms"]) if outputs else None))
    return dict(size=size, debit=debit, comparisons=size*len(keys), gates=outputs)


def schedules(data, original, plans, base):
    schedules = {}
    first = None
    for name in ("corpus","reverse"):
        info = data["results"][name]
        keys, widths = decode(info["events"])
        require(len(keys) == data["distinct"] == 170, "incomplete request stream")
        if first is None:
            first = keys,widths
        else:
            # A first-occurrence label changes under reversal. Check the
            # complete equivalence relation and the byte sequence instead.
            expected = {}
            restored = [expected.setdefault(k,i) for i,k in enumerate(first[0][::-1])]
            require(keys == restored and widths == first[1][::-1], "wrong reverse control")
        result = [panel(size, layer, data["catalogue"], keys, widths, base[name]["no_slot"],
                        original[name]["arms"])
                  for size,layer in zip(WINDOWS,info["panels"],strict=True)]
        prior_steps = plans[name]["lower"]["prefix"]["steps"]
        offline = witness(prior_steps,CEILING-MASK_HEADER,MASK_HEADER)
        require(offline["saved"] == original[name]["prefix_oracle"], "changed witness")
        histogram = Counter(Counter(keys).values())
        unbounded = sightings(keys,len(keys))
        possible = [potential(keys,[seen >= gate for seen in unbounded]) for gate in GATES]
        schedules[name] = dict(population=dict(histogram), panels=result, offline=offline, unlimited=possible)
    return schedules


def paired_wins(rows):
    by_arm = defaultdict(list)
    for item in rows.values():
        for layer in item["panels"]:
            for gate in layer["gates"]:
                for r in gate["arms"]:
                    by_arm[layer["size"],gate["gate"],r["policy"]].append(r)
    return [dict(size=h, gate=g, policy=p, calls=[r["calls"] for r in pair],
                 saved=[r["saved"] for r in pair], copied=[r["copied"] for r in pair])
            for (h,g,p), pair in by_arm.items() if all(map(eligible,pair))]


def replay(data):
    require(digest(CONTROL.read_bytes()) == data["source"] == ANCHOR
            and data["protocol"] == PROTOCOL and same(data["choices"], POLICIES)
            and data["fields"] == list(Step._fields) and same(data["windows"], WINDOWS)
            and same(data["gates"], GATES), "history registration")
    control = read(CONTROL)
    original = prior(control)
    require(set(data["results"]) == set(original), "changed cases")
    references = {tag for case in data["results"].values() for cell in case["panels"]
                  for row in cell["traces"] for tag in row}
    traces = data["catalogue"]
    require(set(traces) == references and all(signature(x) == k for k,x in traces.items()),
            "invalid history catalogue")
    rows = schedules(data,original,read(BASIS)["cases"],control["results"])
    return dict(schedules=rows,both=paired_wins(rows),traces=len(traces))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=FILE)
    path = parser.parse_args().archive
    require(digest(FILE.read_bytes()) == SHA256, "changed history evidence")
    raw = read(path)
    if path != FILE:
        require(same(raw,read(FILE)), "different history capture")
    print(json.dumps(replay(raw), sort_keys=True, indent=2))
