"""Descriptive stratification of one historical campaign. All times and counters are observed."""

from collections import Counter, defaultdict
import csv
import json

import observed
from screen import require


def dist(values):
    a = sorted(values)
    n = len(a)
    return dict(
        n=n,
        minimum=a[0],
        p50=a[(n - 1) // 2],
        p95=a[(95 * n - 1) // 100],
        maximum=a[-1],
        total=sum(a),
    )


def envelope(sizes, mentions, repeat):
    """Maximal charge over unnamed frame assignments. Both inputs descend."""
    require(len(mentions) <= len(sizes), "too few frames")
    return sum(sizes[j] * (n if repeat else 1) for j, n in enumerate(mentions))


def frame_check(inputs, shapes, windows, timed, lost):
    sizes, directory, dictionary = inputs
    result = dict(
        frames=len(sizes),
        top_five=sum(sizes[:5]),
        directory=directory,
        original=sum(sizes),
        dictionary=dictionary,
    )
    for name, items in [("timeouts", timed), ("lost", lost)]:
        keys = [i for i in items if not shapes[i].wildcard and not shapes[i].negated]
        group = dict(cases=len(keys))
        for title, repeat in [("distinct", False), ("mentions", True)]:
            margins = [
                windows[i]["reads"]
                - dictionary
                - directory
                - envelope(sizes, shapes[i].mentions, repeat)
                for i in keys
            ]
            count = sum if repeat else len
            group[title] = dict(
                max_named=max(count(shapes[i].mentions) for i in keys),
                positive=sum(x > 0 for x in margins),
                over_256_MiB=sum(x > 256 << 20 for x in margins),
                minimum=min(margins),
                maximum=max(margins),
            )
        result[name] = group
    return result


def candidate_list(marked, roster, shapes, ids, seg, v5, left):
    prior = Counter()
    strata = defaultdict(set)
    candidates = [
        "position\tcase\tstratum\thttp_seg\thttp_v5\tids_seg\tseg_state\tprior_candidates\trchar_delta\tanon_delta\n"
    ]
    for i in sorted(marked):
        worker = seg[i]["start"]
        strata[str(prior[worker])].add(i)
        row = [
            i + 1,
            roster[i]["case"],
            shapes[i].label,
            seg[i]["status"],
            v5[i]["status"],
            ids[i]["status"],
            left[i]["state"],
            prior[worker],
            left[i]["reads"],
            left[i]["anon_change"],
        ]
        candidates.append("\t".join(map(str, row)) + "\n")
        prior[worker] += 1

    return "".join(candidates).encode("ascii"), strata


def panel_groups(roster, panel):
    groups = defaultdict(set)
    position = {row["case"]: i for i, row in enumerate(roster)}
    for row in csv.DictReader(panel.decode().splitlines(), delimiter="\t"):
        groups[row["rank"]].add(position[row["case"]])
    return groups


def resources(seg, v5, left, right, timed, all_ids, lost, sgood):
    result = {}
    for title, group in (
        ("client", timed),
        ("nonclient", all_ids - timed),
        ("lost", lost),
        ("both_ok", sgood),
    ):
        result[title] = {}
        for layout, windows, rows in (("seg", left, seg), ("v5", right, v5)):
            stats = {
                k: dist(windows[i][k] for i in group)
                for k in ("reads", "io", "rss", "anon", "anon_change")
            }
            stats["wall_ns"] = dist(rows[i]["wall_ns"] for i in group)
            result[title][layout] = stats
    result["client"]["seg"]["fraction_of_total_wall_ns"] = [
        sum(seg[i]["wall_ns"] for i in timed),
        sum(r["wall_ns"] for r in seg),
    ]
    result["lost"]["v5"]["under_ms"] = {
        str(ms): sum(v5[i]["wall_ns"] < ms * 10**6 for i in lost) for ms in (10, 100, 1000)
    }
    return result


def analyze(root, roster, shapes, panel):
    campaign, ids, seg, v5 = observed.read(root, roster)
    sweeps = campaign["sweeps"]
    partial = observed.windows(sweeps[1], ids, partial=True)
    left = observed.windows(sweeps[2], seg)
    right = observed.windows(sweeps[3], v5)
    all_ids = set(range(len(roster)))

    def cases(pred):
        return {i for i, q in enumerate(shapes) if pred(q)}

    def status(run, key):
        return {i for i, r in enumerate(run) if r["status"] == key}

    timed = status(seg, "client_timeout")
    vgood, sgood = status(v5, "ok"), status(seg, "ok")
    lost = vgood & timed
    wild = cases(lambda q: q.wildcard)
    visible = cases(lambda q: q.visible)
    connector = cases(lambda q: q.connector)
    marked = wild | visible | connector
    require(timed <= marked and len(timed) == 137 and len(marked) == 161, "screen coverage")
    require(len(lost) == 74 and lost == vgood - sgood and sgood <= vgood, "delivery contrast")
    require(len(partial) == 137 and "reads" not in partial[-1], "interrupted prefix")

    def census(group):
        return dict(
            n=len(group),
            timeouts=len(group & timed),
            v5_ok=len(group & vgood),
            lost=len(group & lost),
            marked=len(group & marked),
            marked_v5_ok=len(group & marked & vgood),
        )

    def by(key):
        groups = defaultdict(set)
        for i in all_ids:
            groups[key(i)].add(i)
        return {k: census(g) for k, g in groups.items()}

    candidates, strata = candidate_list(marked, roster, shapes, ids, seg, v5, left)
    sets = panel_groups(roster, panel)
    screens = dict(
        wildcards=wild,
        visible=visible,
        connectors=connector,
        any_open=visible | connector,
        wildcard_or_visible=wild | visible,
        added_by_connectors=connector - wild - visible,
        any_star_or_question_or_wildcard=marked | cases(lambda q: q.anchored),
        overlap_wildcard_open=wild & (visible | connector),
        overlap_visible_connector=visible & connector,
    )
    result = dict(
        totals=census(all_ids),
        families=by(lambda i: roster[i]["case"].split("/")[0]),
        syntax=by(lambda i: shapes[i].label),
        screens={name: census(keys) for name, keys in screens.items()},
        by_state=by(lambda i: left[i]["state"]),
        prior_marked_in_process={key: census(group) for key, group in strata.items()},
        v5_seg_first_lost=Counter(
            f"{int(right[i]['state'] != 'retained')},{int(left[i]['state'] != 'retained')}"
            for i in lost
        ),
        status_v5_on_timeouts=Counter(v5[i]["status"] for i in timed),
        authority_on_losses=Counter(roster[i]["authority"] for i in lost),
        marked_escapes=Counter(seg[i]["status"] for i in marked - timed),
        marked_transitions=Counter(v5[i]["status"] + "->" + seg[i]["status"] for i in marked),
        panel=census(set.union(*sets.values())),
        panel_rounds={k: census(g) for k, g in sets.items()},
        frame_check=frame_check(
            observed.frames(root, campaign["design"]["images"]), shapes, left, timed, lost
        ),
        ids_prefix=dict(
            issued=len(partial),
            outcome=sweeps[1]["outcome"],
            covered_by_seg_timeout=Counter(ids[i]["status"] for i in timed),
            covered_by_seg_loss=Counter(ids[i]["status"] for i in lost),
        ),
    )
    result.update(resources(seg, v5, left, right, timed, all_ids, lost, sgood))
    return {
        "candidates.tsv": candidates,
        "analysis.json": (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii"),
    }
