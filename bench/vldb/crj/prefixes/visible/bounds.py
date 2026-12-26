"""A lower projection and an upper restriction onto the existing CRJ cuts."""

from dataclasses import dataclass

from ...oracle.cut import Certificate, minimum
from ...oracle.graph import offline
from ...postings.cut import minimum as posting_minimum
from ...postings.model import Prices
from ..prices import PRICES
from ..refine import Budget, Inspection
from ..report import check
from .observation import Observed


def _axis(observation, p, target, yes, work):
    known = p.first(target)
    if known is not None:
        check(yes, "negative with observed hit")
        return known, known
    if not p.open:
        check(not yes, "positive with exhausted side")
        return p.visible, p.visible
    rank = observation.lower_arrival(p, target) if yes else len(p.keys)
    return rank, work + 1


def _meetings(observation, s, t, f, r):
    known, unseen = [], []
    if f.open and r.open:
        unseen.append((f.visible + 1, r.visible + 1))
    for left, right, reverse in ((f, r, False), (r, f, True)):
        for v, i in left.arrivals.items():
            if v in (s, t) or i > left.visible:
                continue
            hit = right.first(v)
            if hit is not None:
                if not reverse:
                    known.append((i, hit))
            elif right.open:
                j = observation.lower_arrival(right, v)
                unseen.append((j, i) if reverse else (i, j))
    return known, unseen


def _staircases(observation, profiles, answers, meeting, work):
    lower, upper = {}, {}
    for (s, t), yes in answers.items():
        f, r = profiles["f", s], profiles["r", t]
        a, x = _axis(observation, f, t, yes, work)
        b, y = _axis(observation, r, s, yes, work)
        known, unseen = _meetings(observation, s, t, f, r) if yes and meeting else ([], [])
        lower[s, t] = Certificate.witnesses(a, b, known + unseen)
        upper[s, t] = Certificate.witnesses(x, y, known)
    return lower, upper


def _project(profiles, certs, answers, lower, work, alpha, beta):
    """Express the two charges as nested token streams for postings.cut.minimum."""
    levels = {key: set() for key in profiles}

    def order(key, rank, negative):
        p = profiles[key]
        if lower and p.open:
            # An exhaustion buys every forced atom. Earlier purchases
            # may pay the same E without yet owning the whole union.
            return (negative, min(rank, len(p.keys)))
        return (False, rank)

    for (s, t), cert in certs.items():
        for x, y in cert.clauses():
            levels["f", s].add(order(("f", s), x, not answers[s, t]))
            levels["r", t].add(order(("r", t), y, not answers[s, t]))

    streams, positions = {}, {}
    for key, marks in levels.items():
        p = profiles[key]
        stream = streams[key] = []
        charged = delivered = 0
        for full, rank in sorted(marks):
            if not lower and rank > work:
                # Even pure U cannot use >W distinct keys of one stream.
                stream.append((*key, rank, (alpha + beta) * work + 1))
            else:
                # The first guaranteed slots of the open posting are
                # interchangeable with its forced labels, in ordinal order.
                limit = min(rank, len(p.keys) if full else p.boundary)
                check(delivered <= rank and charged <= limit, "nonmonotone projection")
                stream.extend(p.keys[charged:limit])
                if beta and rank > delivered:
                    stream.append((*key, rank, beta * (rank - delivered)))
                charged, delivered = limit, rank
            positions[key, full, rank] = len(stream)

    def translate(key, rank, negative):
        return positions[(key, *order(key, rank, negative))] if rank else 0

    translated = {}
    for (s, t), cert in certs.items():
        negative = not answers[s, t]
        points = [(translate(("f", s), x, negative), translate(("r", t), y, negative))
                  for x, y in cert.points]
        translated[s, t] = Certificate.witnesses(points[-1][0], points[0][1], points[1:-1])
    # Three fields identify shared probes. Four fields identify private
    # delivery increments and the prohibitively costly upper sentinel.
    prices = Prices(price=lambda token: alpha if len(token) == 3 else token[-1])
    return posting_minimum(streams, translated, prices).cost


def _exact(graph, tape):
    batch = offline(graph, map(tuple, tape["pairs"]), tape["plus"], False)
    check(batch.decisions == {(s, t): v for _, s, t, _, v in tape["decisions"]}, "changed answers")
    return batch.meeting if tape["strategy"] == "meeting" else batch.one_sided


@dataclass(frozen=True)
class Interval:
    lower: int
    upper: int
    forced: int


def _request(observation, tape):
    initial = Inspection(observation.graph, tape, Budget(), None).cuts()
    profiles = {}
    for s, t in tape["pairs"]:
        profiles["f", s] = observation.profile("f", s)
        profiles["r", t] = observation.profile("r", t)
    answers = {(s, t): v for _, s, t, _, v in tape["decisions"]}
    work = len(tape["events"])
    lower, upper = _staircases(observation, profiles, answers, tape["strategy"] == "meeting", work)
    forced = _exact(observation.graph, tape)
    streams = {key: p.keys for key, p in profiles.items()}
    result = {"events": Interval(*(minimum(certs).cost for certs in (lower, upper, forced)))}
    for name, (alpha, beta) in PRICES.items():
        if alpha:
            lo = _project(profiles, lower, answers, True, work, alpha, beta)
            hi = _project(profiles, upper, answers, False, work, alpha, beta)
            cost = posting_minimum(streams, forced, Prices(alpha=alpha, beta=beta)).cost
            result[name] = Interval(lo, hi, cost)
    for b in result.values():
        check(0 < b.lower <= b.forced <= b.upper, "inconsistent forced-graph realization")
    check(initial[0].cost <= result["events"].lower <= result["events"].upper <= initial[1].cost <= work,
          "event refinement outside initial interval")
    return dict(initial=[x.cost for x in initial], prices=result)


def reconstruct(tapes):
    """Compute intervals for one group. The caller owns graph and predicate identity."""
    check(tapes, "empty observation group")
    observation = Observed(tapes)
    reports = [_request(observation, tape) for tape in tapes]
    blockable = observation.blockable(max(len(t["events"]) for t in tapes))
    alternate = observation.extra_predecessor(tapes)
    for tape, report in zip(tapes, reports, strict=True):
        report["upper_constructed"] = blockable
        report["one_edge_delta"] = None
        if alternate:
            cost = minimum(_exact(alternate, tape)).cost
            b = report["prices"]["events"]
            check(b.lower <= cost <= b.upper, "added-edge completion outside bounds")
            report["one_edge_delta"] = cost - b.forced
    return reports
