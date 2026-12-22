"""Project the five frozen search schedules into a flat integer ledger."""

from argparse import ArgumentParser
from csv import DictWriter
import json
from pathlib import Path
import sys

import audit
import campaign
import credit
import larger


SUPPLEMENT = "bf6e403bb62b9272e26933c2bd33ddaf195f76ca"


def flatten(event, schedule, cap=audit.LIMIT):
    cases = event["cases"]
    scalar = cases[schedule + "_cache"]
    richer = cases[schedule + "_product"]
    r, p = scalar["counters"], richer["counters"]
    packet = (
        json.loads(event["packet"])
        if isinstance(event["packet"], str)
        else event["packet"]
    )
    status = dict(
        graph=event["name"],
        schedule=schedule,
        cap=cap,
        scalar_reads=r["work"]["reads"],
        product_reads=p["work"]["reads"],
        scalar_bound=r.get("refusal", {}).get("bound", ""),
        product_bound=p.get("refusal", {}).get("bound", ""),
        scalar_rss=scalar["peak"],
        proof_rss=richer["peak"],
    )
    if "refusal" in r or "refusal" in p:
        return dict(**status, admission="incomplete")
    sides = [r["left"], r["right"]]
    axes = {}
    for key in (
        "distinct",
        "classes",
        "seeded",
        "reached",
        "expanded",
        "probes",
        "transitions",
        "jumps",
        "expansion",
    ):
        a, b = (v[key] for v in sides)
        axes["f_" + key] = a
        axes["r_" + key] = b
        axes[key] = a * b if key in ("distinct", "classes") else a + b
    if any(r["open"][k] != p["open"][k] for k in r["open"]):
        raise ValueError("inconsistent sizes")
    return dict(
        **status,
        admission="complete",
        predicate=packet["predicate"],
        predicate_rows=packet["predicate_edges"],
        bytes=event["bytes"],
        rows=packet["rows"],
        decode=r["checks"]["decode"],
        validate=r["checks"]["validate"],
        occurrences=289,
        positive=packet["pairs"],
        rectangles=r["result"]["rectangles"],
        weight=r["result"]["total"],
        **axes,
        setup=r["work"]["reads"] - axes["expansion"],
        packed=r["work"]["reads"],
        aggregate=r["result"]["reserved"],
        proof_reservation=p["result"]["reserved"],
        proof_vectors=p["proof"]["vectors"],
        proof_buffer=p["proof"]["buffer"],
        proof_id_bytes=p["proof"]["ids"] * 8,
        proof_ordinals=packet["pairs"] * 2,
        proof_steps=p["proof"]["steps"],
        proof_swaps=p["proof"]["swaps"],
        reused=r["result"]["reused"],
        improved=r["result"]["improved"],
        prior=r["result"]["prior"],
        fresh=r["result"]["fresh"],
        sorted=r["work"]["sorted"],
        work_slots=r["work"]["buffered"],
        proof_slots=p["work"]["buffered"],
        small=r["cache"]["small"],
        large=r["cache"]["large"],
        references=r["cache"]["refs"],
        service=r.get("meter", {}).get("service", ""),
        residual=sum(
            r.get(s + "_units", {}).get("residual", 0) for s in ("left", "right")
        )
        if "meter" in r
        else "",
        units=sum(r.get(s + "_units", {}).get("count", 0) for s in ("left", "right"))
        if "meter" in r
        else "",
    )


def inputs(primary, extra):
    baseline = larger.parents(primary, extra)
    if (
        credit.read_meta(primary)["revision"] != credit.PRIMARY
        or credit.read_meta(extra)["revision"] != SUPPLEMENT
        or credit.read_meta(extra)["supplemental"]
        != dict(
            primary=audit.digest(primary),
            path=audit.digest(Path(credit.__file__)),
            ceiling=credit.MAX_ATOM,
        )
    ):
        raise ValueError("different primary or credit controls")
    meta, *original, end = map(json.loads, primary.read_text().splitlines())
    if (
        meta["schedules"] != list(audit.SCHEDULES)
        or meta["limit"] != audit.LIMIT
        or not end["unchanged"]
        or end["failed"] != 1
    ):
        raise ValueError("changed denominator")
    return baseline, original, campaign.verify(extra, schedules=credit.SCHEDULES)


def check_partial(event, other, receipt):
    packet = json.loads(event["packet"])
    state = event["cases"]["forward_cache"]["counters"]["open"]
    admission, edges = larger.inspect(
        event, packet, state, audit.SCHEDULES, audit.LIMIT
    )
    expected = {k: [k != "reverse"] * 2 for k in audit.SCHEDULES}
    if admission != expected or event.get("error") != "'result'":
        raise ValueError("different refusals")
    if any(receipt[k] != event[k] for k in ("source", "name", "image")) or (
        receipt["parent"] != larger.PRIMARY
        or receipt["verified"] != len(edges)
        or receipt["sha256"] != audit.edge_digest(edges)
        or receipt["refused"] != ["reverse"]
        or receipt["checked"] != ["forward", "paired"]
    ):
        raise ValueError("incomplete independent edge comparison")
    reference = event["cases"]["forward_product"]["counters"]
    best = min(
        credit.work(event["cases"][k + "_cache"]["counters"])
        for k in ("forward", "paired")
    )
    for policy in credit.SCHEDULES:
        a, b = (
            other["cases"][policy + "_" + k]["counters"] for k in ("cache", "product")
        )
        larger.same_search(a, b)
        measured = credit.measure(policy, a)
        best = min(best, measured["paid"])
        if (
            measured != credit.measure(policy, b)
            or measured["lower"] > best
            or reference["open"] != a["open"]
            or reference["checks"] != a["checks"]
            or reference["proof"]["ids"] != b["proof"]["ids"]
            or [q[:4] for q in reference["rectangle"]]
            != [q[:4] for q in b["rectangle"]]
            or any(
                reference[side][k] != a[side][k]
                for side in ("left", "right")
                for k in ("distinct", "classes", "seeded", "signatures")
            )
        ):
            raise ValueError("changed supplemental evidence")
    return edges


def rows(primary, extra, higher=None, sources=None):
    baseline, original, supplement = inputs(primary, extra)
    for name, a, b in zip(audit.PANELS, original, supplement, strict=True):
        if a["name"] != name or any(
            a[k] != b[k] for k in ("name", "packet", "source", "image", "bytes")
        ):
            raise ValueError("different graphs")
        packet = json.loads(a["packet"])
        if name == larger.NAME:
            edges = check_partial(
                a, b, json.loads(primary.with_name("partial.json").read_text())
            )
        else:
            if "error" in a:
                raise ValueError("unexpected refusal")
            edges = campaign.checks(a, packet, audit.SCHEDULES)
            if a["edges"] != dict(verified=len(edges), sha256=audit.edge_digest(edges)):
                raise ValueError("unverified edges")
            credit.compare(a, b)
        if sources is not None:
            raw = campaign.physical(sources, name)
            if audit.digest(raw) != a["source"]:
                raise ValueError("changed raw data")
            edges.update(campaign.checks(b, packet, credit.SCHEDULES))
            audit.validate_rows(raw, packet, edges)
        for s in audit.SCHEDULES:
            yield flatten(a, s)
        for s in credit.SCHEDULES:
            yield flatten(b, s)
    if higher is not None:
        event, _ = larger.verify(higher, baseline, sources)
        for s in larger.SCHEDULES:
            yield flatten(event, s, larger.CAP)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("primary", type=Path)
    cli.add_argument("extra", type=Path)
    cli.add_argument("--higher", type=Path)
    cli.add_argument("--sources", type=Path)
    opt = cli.parse_args()
    lines = list(rows(opt.primary, opt.extra, opt.higher, opt.sources))
    output = DictWriter(
        sys.stdout, fieldnames=lines[0].keys(), lineterminator="\n", delimiter="\t"
    )
    output.writeheader()
    output.writerows(lines)


if __name__ == "__main__":
    main()
