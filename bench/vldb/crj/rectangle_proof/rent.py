"""Independent row-boundary replay of a linked scan and optional ranked continuation."""
from collections import Counter

from .activation_dispatch import _Observed
from .rank_dispatch import _index, replay as ranked_scan


ADAPTIVE = ("forecast", "rent")


def replay(job, rows, columns, closure, policy, *, denied=False, history=None,
           history_audit=None, original=True, history_limit=None, declined=False, **limits):
    """Given prelude events, recover the guard and partition a full-grid replay."""
    if policy not in ("retire", "switch", *ADAPTIVE):
        raise ValueError("unknown transition policy")
    seen = _Observed(job)
    m, n = len(rows), len(columns)
    opened = {s: next(iter(seen.left[s])) for s in rows if seen.left.get(s)}
    buckets = {}
    for t in columns:
        if seen.right[t]:
            buckets.setdefault(next(iter(seen.right[t])), []).append(t)
    live = sum(map(len, buckets.values()))
    guard = dict(state="prelude", upper=0, axes=0, rows=0, calls=0, events=0,
                 remaining=0, request=0, refund=0)
    totals = Counter(closed_rows=0, closed_columns=0, forward_pairs=0, future_pairs=0,
                     replaced_pairs=0, negative_pairs=0)
    visits, decisions = [], []
    index = 0

    def pair(s, t):
        return (t, s) if job.row else (s, t)

    def done(key, side):
        return job._paths(key)[side].done(job._depths(key)[side])

    def finish(fields=None):
        result = {} if fields is None else dict(fields)
        if policy in ADAPTIVE:
            result.update({"rent_" + k: v for k, v in guard.items()})
        if fields is not None:
            result["contact_jump_limited"] = False
        for name, value in totals.items():
            key = "contact_" + name
            result[key] = value + result.get(key, 0)
        result["contact_index_bytes"] = index
        return visits, decisions, result

    def candidates(s):
        for label, group in buckets.items():
            if label not in (s, opened[s]):
                for t in group:
                    if t != opened[s]:
                        yield t

    upper = sum(1 for s in opened for _ in candidates(s))
    if not upper:
        return finish()
    guard.update(axes=m + n, events=len(job.events), remaining=m * live)
    if policy == "forecast":
        guard.update(upper=upper, state="forecast" if upper > m + n + len(job.events) else "small")
    elif policy == "rent":
        guard["state"] = "retained"
    if history_limit == -1:
        guard["state"] = "denied"

    expired = set()
    credits = Counter()

    def interrupted(start):
        bound = limits.get("refusal")
        if bound is None or len(job.events) < bound:
            return False
        if bound <= start:
            raise ArithmeticError("refusal must end on a fresh purchase")
        # The event is metered before the attempt to retain its result.
        del job.events[bound:]
        job.rounds = job.events[-1][0]
        return True

    if declined:
        for s in rows:
            for t in columns:
                key = pair(s, t)
                start = len(job.events)
                result = job.resolve(key)
                if interrupted(start):
                    return finish()
                if result[-1] != (key[1] in closure[key[0]]):
                    raise ArithmeticError("streaming sign disagrees with closure")
                visits.append(key)
                decisions.append(result)
        return finish()

    def suffix(i):
        offset = len(visits)
        if history is not None:
            active = [t for group in buckets.values() for t in group if t not in expired]
            limits["seed"] = history.recover(seen.right, active).state
            if original:
                limits["retired"] = expired
        release = limits.pop("release", None)
        if release is not None:
            if release < offset:
                raise ValueError("released before first ranked call")
            limits["release"] = release - offset
        extra, answers, fields = ranked_scan(job, rows[i:], columns, closure, "switch",
                                              carried=(expired, credits), **limits)
        visits.extend(extra)
        decisions.extend(answers)
        if "rank_released_calls" in fields:
            fields["rank_released_calls"] += offset
        return finish(fields)

    if policy == "switch" or guard["state"] == "forecast":
        index = _index(m, live, len(buckets), "switch")
        return suffix(0)
    # 64-bit native linked layout, including a sentinel list head.
    index = 512 + 16 * m + 4 * n + 28 * len(buckets) + 4
    for i, s in enumerate(rows, 1):
        if s not in opened:
            continue
        closed = False
        for t in candidates(s):
            key = pair(s, t)
            expected = key[1] in closure[key[0]]
            if closed or t in expired:
                answer = job._answer(key)
                if answer is None or answer[1] != expected:
                    raise ArithmeticError("retired an unresolved or wrong cell")
                continue
            start = len(job.events)
            decision = job.resolve(key)
            if history_limit is not None and start <= history_limit < len(job.events):
                if job.events[history_limit][3] != "fr"[job.anchor]:
                    raise ArithmeticError("history release outside a round boundary")
                guard["state"] = "denied"
            if interrupted(start):
                return finish()
            visits.append(key)
            decisions.append(decision)
            if decision[-1] != expected:
                raise ArithmeticError("linked sign disagrees with closure")
            seen.feed(job.events)
            if history is not None and (guard["state"] == "retained" or history_audit is not None):
                history.visit(s, t, seen, len(job.events) > start, expected)
            if not expected:
                totals["negative_pairs"] += 1
            if done(key, job.anchor):
                totals["closed_columns"] += 1
                expired.add(t)
                for v in rows[i:]:
                    if v in opened and v in seen.right[t]:
                        totals["future_pairs"] += 1
                        credits[v] += 1
            if done(key, job.row):
                closed = True
                totals["closed_rows"] += 1
                totals["replaced_pairs"] += credits[s]
                totals["forward_pairs"] += sum(u in seen.left[s] for u in columns)
        if history_audit is not None:
            pending = [t for group in buckets.values() for t in group if t not in expired]
            history_audit(history, seen.right, pending)
        if guard["state"] != "retained":
            continue
        width = live - len(expired)
        remaining = (m - i) * width
        guard.update(rows=i, calls=len(visits), events=len(job.events), remaining=remaining)
        threshold = m + n + len(job.events)
        if len(visits) <= threshold:
            continue
        if len(visits) > threshold + n:
            raise ArithmeticError("exceeded one-row overshoot")
        if remaining <= threshold:
            guard["state"] = "tail"
        else:
            guard["request"] = _index(0, width, 0, "switch")
            if denied:
                guard["state"] = "denied"
            else:
                guard.update(state="upgrade", refund=index - 16 * m)
                return suffix(i)
    if guard["state"] in ("retained", "tail") and len(visits) > 2 * (m + n + len(job.events)) + n:
        raise ArithmeticError("unfunded prefix overspent")
    return finish()
