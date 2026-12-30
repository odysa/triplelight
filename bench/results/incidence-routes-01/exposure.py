"""Failure-aware post hoc controls for a truncated serial workload."""
from records import ORDER, PAIRS, require, verified
from pairs import joint, label, paired
from tables import ratio, tsv

BUDGETS_MS = (10, 100, 1000, 10000, 60000)


def credited(row, limit):
    return verified(row) and row["wall_ns"] <= limit


def by_deadline(names, attempted):
    """Count misses as zero credit without imputing a response time."""
    for ms in BUDGETS_MS:
        threshold = ms * 1_000_000
        outcomes = [(credited(a,threshold),credited(b,threshold)) for a,b in attempted]
        left = sum(x for x,y in outcomes)
        right = sum(y for x,y in outcomes)
        yield dict(**names, joint_issued=len(attempted), exchange_budget_ms=ms,
                   left_credit=left, right_credit=right,
                   both=sum(x and y for x,y in outcomes),
                   left_only=sum(x and not y for x,y in outcomes),
                   right_only=sum(y and not x for x,y in outcomes),
                   neither=sum(not x and not y for x,y in outcomes),
                   left_rate=ratio(left,len(attempted)), right_rate=ratio(right,len(attempted)))


def fixed_work(names, attempted):
    common = paired(attempted)
    for index, key in enumerate(("left","right")):
        run = [entry[index] for entry in attempted]
        count = sum(verified(r) for r in run)
        failed = [r for r in run if not verified(r)]
        all_calls = sum(r["call_ns"] for r in run)
        ok_calls = sum(pair[index]["call_ns"] for pair in common)
        common_exchange = sum(pair[index]["wall_ns"] for pair in common)
        yield dict(**names, measured=names[key], n=len(run), workers=len({r["start"] for r in run}),
                   verified=count, failed=len(failed),
                   client_timeout=sum(r["status"] == "client_timeout" for r in run),
                   timeout=sum(r["status"] == "timeout" for r in run),
                   all_exchange_ns=sum(r["wall_ns"] for r in run),
                   failure_exchange_ns=sum(r["wall_ns"] for r in failed),
                   sum_call_ns=all_calls, attempts_per_call_second=ratio(len(run)*10**9,all_calls),
                   verified_per_call_second=ratio(count*10**9,all_calls),
                   common_verified=len(common), common_exchange_ns=common_exchange,
                   common_call_ns=ok_calls, common_per_call_second=ratio(len(common)*10**9,ok_calls))


def bounds(names, all_pairs, roster):
    # Preserve every observed result and allow each unissued, referenced
    # position to contribute either zero or one further verified response.
    edges = []
    for side in (0,1):
        issued = [col[side] for col in all_pairs]
        given = sum(verified(r) for r in issued)
        possible = sum(not row["issued"] and ref["authority"] in ("v3","hdt")
                       for ref,row in zip(roster,issued,strict=True))
        edges.append((given,given+possible))
    (ll,lh),(rl,rh) = edges
    require(ll <= lh and rl <= rh, "censor bounds")
    return dict(**names, assigned=len(all_pairs), left_recorded=ll, left_ceiling=lh,
                right_recorded=rl, right_ceiling=rh,
                recorded_right_minus_left=rl-ll, min_difference=rl-lh, max_difference=rh-ll)


def controls(runs, roster):
    windows, deadlines, sensitivity = [], [], []
    for i,j in PAIRS:
        names = label(i,j)
        linked = list(zip(runs[i],runs[j],strict=True))
        attempts = joint(linked)
        windows.extend(fixed_work(names,attempts))
        deadlines.extend(by_deadline(names,attempts))
        sensitivity.append(bounds(names,linked,roster))
    return {"windows.tsv":tsv(windows), "budget.tsv":tsv(deadlines),
            "censoring.tsv":tsv(sensitivity)}
