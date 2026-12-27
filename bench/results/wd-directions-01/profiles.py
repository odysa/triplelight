"""Case-level outcome matrix and seven-policy comparisons on frozen assignments."""

from collections import Counter, defaultdict
from itertools import combinations

import campaign
from campaign import ORDER, POLICIES, require

MODES = ("ids", "http")
SLOTS = {m: [policy + "-" + m for policy in POLICIES] for m in MODES}
ALL = {"both": ORDER, **SLOTS}
MATCH = "verified_match"


def matrix(api, facts, runs):
    """A class number means exactly one observed (count, typed digest, blank count) within this case."""
    rows, issues = {}, defaultdict(list)
    for key in facts.order:
        samples = [runs[name].samples[key] for name in ORDER]
        classes, counts, clock, labels, extra = {}, [], [], [], []
        for row in samples:
            counts.append(api.compare.count(row) if row else None)
            clock.append(row.get(row["mode"] + "_ns") if row else None)
            if row and row["status"] == "ok":
                answer = api.answer(row)
                labels.append(classes.setdefault(answer, len(classes) + 1))
                if key in facts.primary:
                    expected = (*facts.primary[key], facts.blanks.get(key, 0))
                    require(
                        (row["reference"] == "match") == (answer == expected),
                        "independent reference disagreement",
                    )
                else:
                    require(row["reference"] == "unverified", "spurious verified answer")
            else:
                labels.append(None)
            if key in facts.extra:
                result = api.regrade.assess(row, facts.extra[key]) if row else {"status": "unattempted"}
                extra.append(result)
        if len(classes) > 1:
            issues["distinct_typed"].append(key)
        known = set(counts) - {None}
        if len(known) > 1:
            issues["distinct_counts"].append(key)
        if key in facts.counts and known - {facts.counts[key]}:
            issues["wrong_count"].append(key)
        if any(r.get("agreement") is False or r.get("count_only") == "disagree" for r in extra):
            issues["supplemental_conflict"].append(key)
        cells = dict(
            labels=facts.labels[key],
            expected_rows=facts.counts.get(key),
            historical_reasons=facts.doc["recorded"].get(key, []),
            outcome=list(map(api.metrics.outcome, samples)),
            typed_class=labels,
            observed_rows=counts,
            native_ns=clock,
            wall_ns=[r["wall_ns"] if r else None for r in samples],
            worker=[r["start"] if r else None for r in samples],
            aborted=[r.get("aborted", False) if r else None for r in samples],
        )
        if extra:
            cells.update(supplemental=extra, supplemental_rows=facts.extra[key][0])
        rows[key] = cells
    return dict(format="direction-cases-v1", order=ORDER, assignments=facts.order, rows=rows), dict(issues)


def profiles(api, runs, packs, facts):
    result = {}
    for name, run in runs.items():
        p = packs[name]
        scores = p["summary"]["modes"][run.mode]
        m = api.metrics
        all_cases = m.summary(run, facts.order)
        require(
            (all_cases["attempted"], all_cases["correct"], all_cases["unattempted"])
            == (scores["attempted"], scores["typed_match"], scores["missing"]),
            "different primary totals",
        )
        elapsed, aborts, new_worker = defaultdict(list), Counter(), []
        previous = None
        for key, row in run.samples.items():
            if row is None:
                continue
            label = m.outcome(row)
            elapsed[label].append(row["wall_ns"])
            if row.get("aborted"):
                aborts[label] += 1
            if row["start"] != previous:
                new_worker.append(key)
                previous = row["start"]
        window = p["summary"]["residency"]["interval_ns"]
        result[name] = dict(
            receipt_sha256=p["receipt_sha256"],
            issues=p["summary"]["issues"],
            primary=scores,
            all=all_cases,
            memory=m.memory(run) if run.segments is not None else None,
            after_start=new_worker,
            aborts=aborts,
            outcome_wall_ns={k: m.distribution(v) for k, v in elapsed.items()},
            window_per_s={x: m.rate(all_cases[x], window) for x in ("attempted", "complete", "correct")},
            exposure={label: m.summary(run, members) for label, members in exposure(facts).items()},
        )
    return result


def exposure(facts):
    groups = defaultdict(list)
    for key in facts.order:
        groups[facts.labels[key]["exposure"]].append(key)
    return groups


def tails(metrics, left, right, keys):
    """Exact integer regressions. No division by a zero native clock."""
    require(left.mode == right.mode, "incomparable clocks")
    field = left.mode + "_ns"
    values = [(k, left.samples[k][field], right.samples[k][field]) for k in keys]
    deltas = [b - a for _, a, b in values]
    slower = [(k, a, b) for k, a, b in values if 2 * b > 3 * a]
    faster = [(k, a, b) for k, a, b in values if 2 * a > 3 * b]

    def extreme(sign):
        pool = [r for r in values if sign * (r[2] - r[1]) > 0]
        return sorted(pool, key=lambda r: (sign * (r[1] - r[2]), r[0]))[:10]

    return dict(
        n=len(keys),
        left=metrics.clocks([left.samples[k] for k in keys]),
        right=metrics.clocks([right.samples[k] for k in keys]),
        right_minus_left_ns=metrics.distribution(deltas),
        ties=deltas.count(0),
        right_faster=sum(v < 0 for v in deltas),
        right_slower=sum(v > 0 for v in deltas),
        zero_clock_pairs=sum(a * b == 0 for _, a, b in values),
        right_over_1_5x=slower,
        left_over_1_5x=faster,
        largest_regressions=extreme(1),
        largest_improvements=extreme(-1),
    )


def cohort(api, runs, cases, names):
    indexes = [ORDER.index(n) for n in names]
    matched, complete, agree = [], [], []
    for k, row in cases["rows"].items():
        if all(row["outcome"][i] == MATCH for i in indexes):
            matched.append(k)
        classes = {row["typed_class"][i] for i in indexes}
        if None not in classes:
            complete.append(k)
            if len(classes) == 1:
                agree.append(k)
    require(set(matched) <= set(agree), "conflicting common reference")
    summaries = {}
    for name in names:
        selected = [runs[name].samples[k] for k in matched]
        summaries[name] = dict(
            native=api.metrics.clocks(selected),
            request_wall_ns=api.metrics.distribution(r["wall_ns"] for r in selected),
        )
    return dict(
        selected=len(cases["rows"]),
        complete=len(complete),
        equal_typed=len(agree),
        common=len(matched),
        ids=matched,
        verified_clocks=summaries,
    )


def paired(api, runs, cases, fixed, groups):
    """42 same-mode pairs. Seven interface comparisons have no common clock."""
    keys = cases["assignments"]
    m = api.metrics
    comparisons = {}
    frames = {
        name: {k: r or {"status": "unattempted"} for k, r in run.samples.items()} for name, run in runs.items()
    }
    for left, right in [
        *combinations(SLOTS["ids"], 2),
        *combinations(SLOTS["http"], 2),
        *zip(SLOTS["ids"], SLOTS["http"]),
    ]:
        a, b = runs[left], runs[right]
        pair = m.comparison(a, b, keys, timed=False)
        answers = api.compare.pair(frames[left], frames[right])
        require(
            pair["typed_disagreements"] == answers["different_answers"]
            and pair["matches"]["lost_ids"] == answers["lost_matches"]
            and pair["matches"]["gained_ids"] == answers["gained_matches"],
            "pair verdicts",
        )
        pair.update(
            {
                k: answers[k]
                for k in (
                    "gained_completion",
                    "lost_completion",
                    "both_complete",
                    "equal_answers",
                    "equal_unverified",
                    "both_incomplete",
                    "tied_count_different_answer",
                    "count_only",
                    "count_disputes",
                )
            }
        )
        if a.mode == b.mode:
            equal = [k for k in keys if m.outcome(a.samples[k]) == m.outcome(b.samples[k]) == MATCH]
            pair["matches"] = m.match_changes(a, b, keys, True)
            require(len(equal) == pair["matches"]["retained"], "pair denominator")
            pair["verified_pair"] = tails(m, a, b, equal)
            if left.startswith("baseline-"):
                pair["verified_seven"] = tails(m, a, b, fixed[a.mode]["ids"])
                pair["verified_fourteen"] = tails(m, a, b, fixed["both"]["ids"])
                pair["verified_seven_by_exposure"] = {
                    label: tails(m, a, b, [k for k in fixed[a.mode]["ids"] if k in members])
                    for label, members in groups.items()
                }
        comparisons[left + "/" + right] = pair
    return comparisons


def structural(api, facts, cases, fixed, pairs):
    """Reuse the W1 label and overlapping-site machinery, replacing its four-slot assumptions."""
    slots = {name: {k: r["outcome"][i] for k, r in cases["rows"].items()} for i, name in enumerate(ORDER)}
    changes = {"common_verified": [set(group["ids"]) for group in fixed.values()]}
    for field in ("gained", "lost", "gained_completion", "lost_completion"):
        values = []
        for name in ORDER:
            mode = name.split("-")[1]
            pair = pairs.get("baseline-" + mode + "/" + name)
            values.append(
                set()
                if not pair
                else set(pair[field] if field.endswith("completion") else pair["matches"][field + "_ids"])
            )
        changes["vs_baseline_" + field] = values
    axes = {}
    for axis in ("reference", "expected_size", "supplement", "exposure"):
        labels = sorted({v[axis] for v in facts.labels.values()})
        axes[axis] = labels
        changes[axis] = [{k for k, v in facts.labels.items() if v[axis] == label} for label in labels]
    tables = api.shapes.tables(facts.labels, facts.sites, slots, changes)
    selected = {k: facts.labels[k] for k in facts.primary}
    sites = {k: v for k, v in facts.sites.items() if k in selected}
    primary = api.shapes.tables(selected, sites, slots, changes)
    for i, name in enumerate(ORDER):
        require(
            sum(v[i] for v in tables["all"]["statuses"].values()) == len(facts.order), "shape table denominator"
        )
    partitions = {}
    for axis, labels in axes.items():
        groups = {}
        for label, keys in zip(labels, changes[axis], strict=True):
            outcomes = [Counter(column[k] for k in keys) for column in slots.values()]
            groups[label] = dict(
                cases=len(keys),
                statuses={
                    outcome: [group[outcome] for group in outcomes]
                    for outcome in sorted(set().union(*outcomes))
                },
                common_verified=[len(keys & group) for group in changes["common_verified"]],
            )
        partitions[axis] = groups
    return dict(
        columns=dict(common_verified=list(fixed), **axes), partitions=partitions, primary_only=primary, **tables
    )


def supplementary(facts, cases):
    """An independent diagnostic. It never changes the primary V3 assignment."""
    rows = cases["rows"]
    scores = {}
    for i, name in enumerate(ORDER):
        c = Counter()
        for key in facts.extra:
            value = rows[key]["supplemental"][i]
            if "agreement" in value:
                c["agree" if value["agreement"] else "disagree"] += 1
            else:
                c[value["status"]] += 1
        scores[name] = c
    common = [
        k for k in facts.order if k in facts.extra and all(r.get("agreement") for r in rows[k]["supplemental"])
    ]
    return dict(selected=len(facts.extra), per_slot=scores, common_agreement=common)


def analyze(api, facts, packs):
    runs, residency = campaign.bind(api, facts, packs)
    cases, issues = matrix(api, facts, runs)
    slots = profiles(api, runs, packs, facts)
    observed = {}
    for name, slot in slots.items():
        problems = list(slot["issues"])
        if slot["all"]["attempted"]:
            source = observed.setdefault(packs[name]["samples_sha256"], name)
            if source != name:
                problems.append("duplicate_ledger_with_" + source)
        if residency[name]["exit_code"] != int(bool(slot["primary"]["typed_wrong"])):
            problems.append("unexpected_exit")
        if slot["all"]["funnel"].get("error"):
            problems.append("error")
        if problems:
            issues[name] = problems
    fixed = {k: cohort(api, runs, cases, names) for k, names in ALL.items()}
    groups = {label: set(keys) for label, keys in exposure(facts).items()}
    pairs = paired(api, runs, cases, fixed, groups)
    shapes = structural(api, facts, cases, fixed, pairs)
    gates = facts.doc
    history = {
        k: gates[k]
        for k in ("source", "full", "eligible", "other_candidate", "disjoint", "eligible_batch_sums")
    }
    report = dict(
        format="direction-report-v1",
        order=ORDER,
        scheduled=len(ORDER) * len(facts.order),
        attempted=sum(s["all"]["attempted"] for s in slots.values()),
        primary_cases=len(facts.primary),
        problems=issues,
        runs=slots,
        residency=residency,
        common=fixed,
        pairs=pairs,
        shapes=shapes,
        historical_observer=history,
        current_dispatch_measured=False,
        supplemental=supplementary(facts, cases),
    )
    return {"summary": report, "cases": cases}
