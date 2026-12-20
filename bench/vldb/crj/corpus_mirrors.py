#!/usr/bin/env python3
"""Check matched WDBench mirror contrasts and reconcile capped answers at the larger limit."""
import argparse
from collections import Counter
import gzip
from pathlib import Path
import sys

import corpus
import corpus_cohort as cohort
import corpus_cohort_pack as panel
from corpus_mirror_design import coefficients, contrast, design, effects, elapsed_gap
from corpus_pack import LINKS, LINKS_HASH, POLICIES, digest, encoded, parse, pinned, require


WITNESS = "c2rpqs/143"


def attempts(groups, mode, keys, model):
    """Keep every chronological pass. CPU deltas need two readings from the same live worker."""
    grid = {}
    for arm, rows in groups.items():
        by_key = {k: [] for k in keys}
        slots = [i for block in model[arm]["workers"] for i in block]
        require(len(rows) == len(slots) * len(keys), "missing mirror slot")
        age = 0
        for j, row in enumerate(rows):
            i, position = divmod(j, len(keys))
            k = keys[position]
            require((row["id"], row["arm"], row["worker"], row["block"], row["repeat"]) ==
                    (k, arm, slots[i], i // 2, 0), "incorrect mirror order")
            previous = rows[j-1] if position else None
            following = previous is not None and previous["start"] != row["start"]
            age = age + 1 if previous and not following else 1
            ticks = None
            if previous and not following and "cpu_ticks" in previous and "cpu_ticks" in row:
                ticks = row["cpu_ticks"] - previous["cpu_ticks"]
                require(ticks >= 0, "decreasing process CPU")
            fields = dict(id=k, arm=arm, block=row["block"], half=i % 2, worker=row["worker"], start=row["start"],
                          process_slot=age, after_restart=int(following), status=row["status"], wall_ns=row["wall_ns"],
                          meter_ns=row.get(mode + "_ns"), cpu_delta_ticks=ticks, hwm_bytes=row.get("hwm_bytes"),
                          result_rows=row["typed"][0] if "typed" in row else row.get("observed_rows", row.get("id_rows")))
            fields.update({field: row["cgroup"][field + "_delta"] for field in sorted(panel.DELTAS)})
            by_key[k].append(fields)
        grid[arm] = by_key
    return grid


def chronological(grid):
    rows = [r for cells in grid.values() for records in cells.values() for r in records]
    rows.sort(key=lambda r: r["worker"])
    return rows


def tsv(rows):
    lines = ["\t".join(rows[0])]
    lines.extend("\t".join("" if v is None else str(v) for v in r.values()) for r in rows)
    return ("\n".join(lines) + "\n").encode()


def summarize(rows):
    positions = [v for r in rows.values() for v in r["half_deltas_ns"]]
    counts = {}
    for label, condition in (("win", lambda n: n < 0), ("loss", lambda n: n > 0)):
        counts[label + "_passes"] = sum(map(condition, positions))
        counts[label + "_all_four"] = [k for k, r in rows.items() if all(map(condition, r["half_deltas_ns"]))]
    return dict(**counts, ties=positions.count(0), ordinary=Counter(r["ordinary"] for r in rows.values()),
                adjusted=Counter(r["adjusted"] for r in rows.values()),
                inconsistent_blocks=[k for k, r in rows.items() if len(set(r["block_signs"])) > 1],
                sign_changes=[k for k, r in rows.items() if r["ordinary"] != r["adjusted"]],
                meter_delta_ns=sum(r["meter_delta_ns"] for r in rows.values()), by_query=rows)


def timing(manifest, groups, elapsed_ceiling_ns):
    keys = list(manifest["query_sha256"])
    mode = manifest["mode"]
    model = design(manifest["schedule"])
    grid = attempts(groups, mode, keys, model)
    timeline = chronological(grid)
    starts = {k: {} for k in keys}
    elapsed = 0
    for r in timeline:
        starts[r["id"]][r["worker"]] = elapsed
        elapsed += r["wall_ns"]
    residual = elapsed_ceiling_ns - elapsed
    require(residual >= 0, "serial wall exceeds elapsed budget")
    common = [k for k in keys if all(r["status"] == "ok" for g in grid.values() for r in g[k])]
    meters = {a: {k: [r["meter_ns"] for r in g[k]] for k in common} for a, g in grid.items()}
    estimates = {a: {k: (ns, effects(meters["main"][k], ns, model[a]["weights"])) for k, ns in data.items()}
                 for a, data in meters.items()}
    arms = {}
    for arm, g in grid.items():
        rows = [r for batch in g.values() for r in batch]
        selected = [r for r in rows if r["id"] in common]
        pairs = {}
        for ref in ("main", "disabled"):
            if ref == arm:
                continue
            changes = {k: contrast(estimates[ref][k], estimates[arm][k]) for k in common}
            ordinary = coefficients(model, ref, arm, False)
            adjusted = coefficients(model, ref, arm, True)
            for k, record in changes.items():
                left, right = grid[ref][k], g[k]
                ticks = [r["cpu_delta_ticks"] for r in left + right]
                record["cpu_tick_delta"] = sum(ticks[4:]) - sum(ticks[:4]) if None not in ticks else None
                record["restart_mismatches"] = sum(x["after_restart"] != y["after_restart"] for x, y in zip(left, right))
                record["worker_age_mismatches"] = sum(x["process_slot"] != y["process_slot"] for x, y in zip(left, right))
                record["start_gap_ns"] = elapsed_gap(starts[k], ordinary, residual)
                record["adjusted_start_gap_ns"] = elapsed_gap(starts[k], adjusted, residual)
            pairs[ref] = summarize(changes)
        positive = [r["read_bytes"] for r in selected]
        arms[arm] = dict(
            attempts=len(rows), statuses=Counter(r["status"] for r in rows), wall_ns=sum(r["wall_ns"] for r in rows),
            witness={f: [r[f] for r in g[WITNESS]] for f in ("status", "wall_ns", "meter_ns")},
            common_meter_ns=sum(r["meter_ns"] for r in selected), common_wall_ns=sum(r["wall_ns"] for r in selected),
            common_read_bytes=sum(positive) if None not in positive else None,
            common_positive_read_slots=sum(bool(x) for x in positive) if None not in positive else None,
            restarts=sum(r["after_restart"] for r in rows), comparisons=pairs)
    return dict(common=common, excluded=[k for k in keys if k not in common], model=model, arms=arms,
                unclocked_ceiling_ns=residual), tsv(timeline)


def large(standard, expanded, answers):
    """Compare diagnostics only. A changed policy build or cap prevents timing attribution."""
    a, b = standard, expanded
    keys = list(b["query_sha256"])
    require(set(keys) == set(answers), "large-cap sample differs from HDT keys")
    arms = {}
    for arm in ("main", *POLICIES, "matching"):
        current = b["cells"][arm]
        baseline = a["cells"].get(arm, {})
        checks, changes, drift = {}, Counter(), {}
        for k in keys:
            row = current[k]
            checked = row.get("typed") == answers[k]
            batches = [x for x in row["batches"] if x["eligible"]]
            checks[k] = dict(status=row["status"], hdt_match=checked, response_bytes=row.get("bytes"),
                             events=sum(x["events"] for x in batches),
                             strategies=[x["strategy"] for x in batches],
                             factor_records=len(row["factor_stats"]) if "factor_stats" in row else None)
            if arm in a["cells"]:
                old = baseline[k]
                changes[old["status"] + "/" + row["status"]] += 1
                if arm != "main":
                    def counts(r):
                        return [[x[f] for f in cohort.COUNTERS] for x in r["batches"] if x["eligible"]]
                    if counts(old) != counts(row):
                        drift[k] = dict(standard=counts(old), expanded=counts(row))
        role = "main" if arm == "main" else "release"
        arms[arm] = dict(same_binary=a["binaries"][role] == b["binaries"][role] if baseline else None,
                         hdt_matches=sum(c["hdt_match"] for c in checks.values()), transitions=changes,
                         changed_work=drift, by_query=checks)
    return arms


def report(folder):
    reference = cohort.report(folder)
    require(not reference["issues"], "subgroup validation issues, retain cohort report")
    observer = corpus.load(folder)[0][corpus.OBSERVER]
    answers = pinned(LINKS, LINKS_HASH)["answers"]
    diagnostics, trials, tables = {}, {}, {}
    for tag, expected in reference["packs_sha256"].items():
        phase, mode = panel.TAGS[tag]
        raw = gzip.decompress((folder / "cohorts" / (tag + ".json.gz")).read_bytes())
        require(digest(raw) == expected, "trial drift")
        manifest, groups, _ = panel.validate(parse(raw), tag, observer)
        if phase == "timing":
            stamps = reference["campaigns"][tag]["utc_seconds"]
            trials[mode], tables[mode] = timing(manifest, groups, (stamps["complete"] - stamps["receipt"] + 1) * 10**9)
            require(trials[mode]["common"] == reference["campaigns"][tag]["timing"]["common"], "different matched set")
        else:
            cells = {a: {r["id"]: r for r in rows} for a, rows in groups.items()}
            diagnostics[phase, mode] = dict(cells=cells, query_sha256=manifest["query_sha256"], binaries=manifest["binaries"])
    caps = {m: large(diagnostics["audit", m], diagnostics["answers", m], answers)
            for m in ("ids", "http") if ("answers", m) in diagnostics}
    return dict(format="crj-mirror-v1", cohort_report_sha256=digest(encoded(reference)), timing=trials,
                large_cap=caps, ledger_tsv_sha256={m: digest(t) for m, t in tables.items()},
                pending=reference["pending"]), tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--complete", action="store_true")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--rows", choices=("ids", "http"))
    action.add_argument("--verify", type=Path)
    args = parser.parse_args()
    summary, ledgers = report(args.folder)
    if args.verify:
        require(args.verify.read_bytes() == encoded(summary), "mirror report drift")
    elif args.rows:
        require(args.rows in ledgers, "requires completed timing interface")
        sys.stdout.buffer.write(ledgers[args.rows])
    else:
        sys.stdout.buffer.write(encoded(summary))
    if args.complete and summary["pending"]:
        raise SystemExit("missing subgroup archives")


if __name__ == "__main__":
    main()
