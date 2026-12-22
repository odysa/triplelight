"""Audit every causal transition using anonymous prices, without the geometry or the controller."""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_pack import require, same, uint
from cache_replay import ROOT, read
from causal import IDLE, MAX, Step
from causal_study import POLICIES, PROTOCOL, SOURCE
from placement_replay import FILE as BASIS, replay as placement
from prepare import digest
from source_fences import MASK_HEADER
from source_screen import signature


FILE = ROOT/"causal.json.gz"
SHA256 = "67966074323e47537ed6b46fce1b4c54c8e50cc6df03cf245c6c4a74c9c99d28"


def choice(step, policy, key, score, lower, budget):
    if step.overlap and step.hit <= lower+budget:
        return "hit"
    protect = {"stay": True, "last": False, "large": key >= step.offer, "rent": score >= step.offer}
    if key and step.carrying <= lower and (not step.offer or protect[policy.replacement]):
        return "hold"
    return "fill" if step.offer else "idle"


def report(policy, reference, trace):
    cap = stock = policy.ceiling-MASK_HEADER
    bank = score = payload = lifetime = debited = credit = 0
    used = False
    totals = Counter(dict(hits=0, fills=0, holds=0, idles=0, saved=0, copied=0, calls=0,
                          unused=0, wasted=0, refunds=0, spent=0, declined=0, tested=0,
                          bypass=0, skipped=0, evictions=0, peak=0, occupied=0, credit_peak=0))
    for (lower, upper), line in zip(reference, trace, strict=True):
        x = Step(*line)
        require(all(uint(v) for v in line[1:]) and x.prior == payload and x.overlap <= payload
                and (payload or x.carrying == 0) and (x.overlap or x.hit == 0),
                "unbacked resident")
        budget = bank if policy.calls == "bank" else 0
        action = choice(x, policy, payload, score, lower, budget)
        require(x.action == action, "decision changed")
        require((action != "hit" or not x.tested) and x.offer <= stock
                and (x.offer or not x.fill and not x.reuse), "invalid offer")
        if x.offer:
            after = min(MAX, budget+lower-x.fill) if policy.calls == "bank" else 0
            require(x.tested and x.fill <= lower+budget and x.reuse <= lower+after,
                    "unfunded fill or immediate repeat")
        expected = {"hold": x.carrying, "hit": x.hit, "idle": upper, "fill": x.fill}
        require(x.reads == expected[action] and x.copied == (x.offer if action == "fill" else 0)
                and x.saved == (x.overlap if action == "hit" else 0), "altered work")
        delta = 0 if action == "idle" else lower-x.reads
        credit += delta
        bank = min(MAX, bank+delta)
        if policy.copies == "bounded":
            stock = min(cap, stock+x.saved-x.copied)
        if action in ("idle", "fill"):
            if payload and not used:
                totals.update(unused=1, wasted=payload)
            totals["evictions"] += bool(payload)
            used = False
            payload = score = lifetime = x.copied
            debited = 0
        elif action == "hit":
            used = True
            score = min(cap, score+x.saved)
            lifetime += x.saved
        elif policy.replacement == "rent":
            score -= x.offer
            debited += x.offer
            totals["declined"] += x.offer
        charge = MASK_HEADER+payload if payload else IDLE
        require((x.bank, x.score, x.stock, x.held) == (bank, score, stock, charge)
                and 0 <= bank <= credit and 0 <= score <= cap and stock >= 0
                and debited+score <= lifetime, "credit or charge mismatch")
        totals[action+"s"] += 1
        totals.update(saved=x.saved, copied=x.copied, calls=x.reads, tested=x.tested, occupied=charge,
                      refunds=max(0,delta), spent=max(0,-delta), bypass=int(action != "hit" and x.overlap > 0),
                      skipped=int(action == "hold" and x.overlap > 0))
        totals["peak"] = max(totals["peak"], charge)
        totals["credit_peak"] = max(totals["credit_peak"], credit)
        require(policy.copies != "bounded" or totals["copied"] <= cap+totals["saved"],
                "overdrawn copy limit")
    if payload and not used:
        totals.update(unused=1, wasted=payload)
    totals.update(credit=credit, stock=stock, net=totals["saved"]-totals["copied"])
    return dict(totals)


def paired(row):
    require(type(row) is list and len(row) == 2 and all(uint(x) for x in row)
            and row[0] <= row[1], "invalid interval")


def replay(data):
    require(digest(BASIS.read_bytes()) == SOURCE and data["protocol"] == PROTOCOL
            and data["source"] == SOURCE and data["idle"] == IDLE and data["header"] == MASK_HEADER
            and data["fields"] == list(Step._fields) and same(data["choices"], POLICIES),
            "changed comparison")
    baseline = placement(read(BASIS))
    require(set(data["results"]) == set(baseline), "missing order")
    entries = data["catalogue"]
    refs = {t for group in data["results"].values() for t in group["traces"]}
    require(set(entries) == refs and all(signature(entries[k]) == k for k in refs), "invalid trace linkage")
    outputs = {}
    for name, info in data["results"].items():
        for field in ("no_slot", "empty"):
            rows = info[field]
            require(len(rows) == 170, "incomplete control")
            for pair in rows:
                paired(pair)
        empty = info["empty"]
        require(empty == info["no_slot"] and sum(a for a,b in empty) == sum(b for a,b in empty) == 220,
                "the controller changed the control")
        prior = baseline[name]["scores"]["prefix"]
        require(not prior["gap"], "unresolved prefix comparison")
        arms = []
        for policy, tag in zip(POLICIES, info["traces"], strict=True):
            r = report(policy, empty, entries[tag])
            require(r["calls"]+r["credit"] == 220, "call count discrepancy")
            arms.append(dict(policy=policy, trace=tag, **r))
        outputs[name] = dict(prefix_oracle=prior["guaranteed"], arms=arms,
                             strict=sum(r["calls"] < 220 for r in arms),
                             neutral=sum(r["calls"] == 220 and r["saved"] > 0 for r in arms),
                             no_hit=sum(not r["saved"] for r in arms),
                             net_positive=sum(r["net"] > 0 for r in arms),
                             work_classes=len({(r["calls"],r["saved"],r["copied"]) for r in arms}),
                             traces=len(set(info["traces"])))
    return outputs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=FILE)
    path = parser.parse_args().archive
    require(digest(FILE.read_bytes()) == SHA256, "changed transfer")
    data = read(path)
    if path != FILE:
        require(same(data, read(FILE)), "changed capture")
    print(json.dumps(replay(data), indent=2, sort_keys=True))
