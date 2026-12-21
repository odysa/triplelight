"""Untimed embedded ID diagnostics for unary selection on a bound path key."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from ..wdbench.budget_report import FIELDS, records, validate
from ..wdbench.prepare import cases, digest, manifest
from .prefixes.capture import MANIFEST, REFERENCE, reference


BASE = "599025cb7bf2f44daa7a565228f719d166716606"
PRIMARY = ("c2rpqs/123", "c2rpqs/124", "c2rpqs/126", "c2rpqs/127")
CONTROL_HASHES = {
    "paths/213": "741eedd211ac4abca4df99bca335e57f52a5e205acfbc02fc06835c8beaea0e1",
    "paths/510": "ef87049b47d650487348c567fe1b933fa3cce5ffb8384753792670dd2097444d",
    "c2rpqs/272": "046492905e1a36cf90596ab9b90486ac107899d4ec47b49b5c40499ab1b71aca",
}
CONTROLS = tuple(CONTROL_HASHES)
LADDER = (64, 32, 16, 8, 4, 2, 1)
HISTORY = REFERENCE.parent.parent / "vldb-wave75"
ARM = ("baseline", "unset", "bound")
PAIR_ARMS = ("baseline", "preview", "unset", "bound")
PAIR_FIELDS = ("selection_prefixes", "selection_tests", "selection_template_bytes", "selection_batch_bytes")
PAIR_PRIMARY = "paths/213"
PAIR_CAPS = (256, 8, 2, 1)
MAX_ROWS, MAX_BYTES = 1_000_000, 512 << 20
COLUMNS = (*FIELDS, "force_rows", "saturated")
PROTOCOL = dict(version=1, cache_mib=1024, rayon=2, timeout=60, supervisor=75,
                max_rows=MAX_ROWS, max_bytes=MAX_BYTES, memory_fields=list(COLUMNS))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def design(ladder=False, pair=False):
    cells = [
        (1024, "default", PRIMARY + CONTROLS), (1024, "meeting", PRIMARY),
        (128, "default", PRIMARY), (96, "default", PRIMARY),
    ]
    require(not (ladder and pair), "incompatible schedules")
    arms = PAIR_ARMS if pair else ARM
    if pair:
        cells = [(1024, "default", PRIMARY + CONTROLS), (96, "default", PRIMARY)]
        cells.extend((cap, "default", (PAIR_PRIMARY,)) for cap in PAIR_CAPS)
    if ladder:
        cells = [(cap, "default", PRIMARY) for cap in LADDER]
    for cap, scheduler, keys in cells:
        forward = [(key, arm) for key in keys for arm in arms]
        for mirror, order in enumerate((forward, reversed(forward))):
            for key, arm in order:
                yield dict(case=key, arm=arm, budget_mib=cap, scheduler=scheduler, mirror=mirror)


def oracle():
    ref = reference()
    history = HISTORY / "derived.json"
    jena = json.loads(history.read_bytes())
    sweep = json.loads((HISTORY / "sweep7-ids.json").read_bytes())
    require(all(r["graph"] == ref["graph_variant"] and r["hdt_sha256"] == ref["hdt_sha256"]
                and r["mapping_sha256"] == ref["mapping_sha256"] for r in (jena, sweep))
            and sweep["base_sha256"] == MANIFEST
            and sweep["manifest_sha256"] == jena["manifest_sha256"], "different graph provenance")
    controls = jena["modes"]["jena"]["outcomes"]
    answers = {k: ref["answers"][k] for k in PRIMARY}
    answers.update({k: controls[k] for k in CONTROLS})
    require(all(isinstance(v, list) and len(v) == 2 for v in answers.values()), "missing oracle")
    hashes = {k: ref["query_sha256"][k] for k in PRIMARY} | CONTROL_HASHES
    meta = dict(base_revision=BASE, queries=hashes, manifest=MANIFEST, expected_triples=ref["expected_triples"],
                hdt_reference=digest(REFERENCE.read_bytes()), jena_reference=digest(history.read_bytes()),
                full_manifest=jena["manifest_sha256"], **PROTOCOL)
    return answers, meta


def plan_summary(lines):
    """Only emit validated counts, pattern positions and fixed route names."""
    result = []
    for line in lines:
        if not line.startswith("plan_trace ") or (
                "path_selection=" not in line and " access=path-membership " not in line):
            continue
        header, *steps = line.split(" | ")
        fields = dict(kv.split("=", 1) for kv in header.split()[1:])
        where = fields.get("path_selection", "stream")
        require(where in ("late", "bound", "stream", "lookahead", "pair"), "unknown selection position")
        summary = dict(position=where, out=int(fields["out"]),
                       order=[int(x) for x in fields.get("order", "").split(",") if x], steps=[])
        for step in steps:
            counts = re.search(r" in=(\d+) out=(\d+)(?: kept=\d+)? us=\d+$", step)
            require(counts, "missing plan counters")
            summary["steps"].append(list(map(int, counts.groups())))
        if where == "pair":
            for item in PAIR_FIELDS:
                summary[item] = int(fields[item])
            if "selection_resumed" in fields:
                summary["selection_resumed"] = int(fields["selection_resumed"])
        if where == "lookahead":
            for item in ("selection_probes", "selection_choices"):
                summary[item] = int(fields[item])
        if where == "bound":
            for item in ("selection_in", "selection_kept", "selection_bytes"):
                summary[item] = int(fields[item])
        result.append(summary)
    return result


def read_reply(out, case, triples):
    from run import check_body
    from worker import PIPE_STATUSES

    require(out.readline(80) == f"ready {triples}\n".encode(), "wrong graph size")
    status, ns, rows, size = out.readline(128).decode("ascii").split()
    count, length = int(rows), int(size)
    require(status in PIPE_STATUSES and min(count, length, int(ns)) >= 0 and length <= MAX_BYTES
            and (status == "ok") == bool(length), "invalid frame")
    body = out.read(length)
    require(len(body) == length and not out.read(), "truncated or extra frame")
    if not body:
        return dict(status=status)
    result = check_body(body, case.variables, MAX_ROWS, count)
    if result["status"] == "ok":
        result["ordered"] = digest(body)
    return result


def attempt(binary, store, case, folder, trial, triples):
    from worker import worker_env

    cap = trial["budget_mib"]
    command = [binary, store, "1024", "60", str(cap), str(MAX_ROWS), str(MAX_BYTES)]
    folder.mkdir(mode=0o700)
    log = folder / "budget"
    log.touch(exist_ok=False)
    env = worker_env(argparse.Namespace(
        trace_plan=True, memory_log=log, crj_select="bound" if trial["arm"] in ("preview", "bound") else None,
        crj="meeting" if trial["scheduler"] == "meeting" else None))
    env["RAYON_NUM_THREADS"] = "2"
    path = folder / "plan"
    row = dict(status="worker_error", exit=None, ledger=None, plans=None, **trial)
    with tempfile.TemporaryDirectory(dir=folder) as scratch, tempfile.TemporaryFile(dir=folder) as out:
        env["TRIPLELIGHT_SCRATCH_DIR"] = scratch
        with path.open("xb") as err:
            try:
                proc = subprocess.run(command, env=env, input=case.query+b"\n", stdout=out,
                                      stderr=err, timeout=PROTOCOL["supervisor"])
                row["exit"] = proc.returncode
                if proc.returncode == 0:
                    out.seek(0)
                    row.update(read_reply(out, case, triples))
            except subprocess.TimeoutExpired:
                row["status"] = "supervisor_timeout"
            except (ValueError, UnicodeError):
                row["status"] = "protocol_error"
        row["leftovers"] = len(list(Path(scratch).iterdir()))
    try:
        budget, = records(log, 1, cap)
        row["ledger"] = [budget[k] for k in COLUMNS]
    except (ValueError, TypeError):
        pass
    try:
        row["plans"] = plan_summary(path.read_text().splitlines())
    except (ValueError, KeyError):
        pass
    return row


def capture(args):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wdbench"))
    require(not any(k.startswith(("TL_", "TRIPLELIGHT_")) for k in os.environ),
            "clear inherited experiments")
    os.umask(0o077)
    answers, meta = oracle()
    require(digest((args.store / "MANIFEST").read_bytes()) == MANIFEST, "wrong disk manifest")
    pool = cases(args.source, "full")
    full = digest((json.dumps(manifest(pool, "full"), indent=2)+"\n").encode())
    selected = {c.key: c for c in pool if c.key in answers}
    hashes = {k: digest(c.query) for k, c in selected.items()}
    require(full == meta["full_manifest"] and hashes == meta["queries"], "wrong query bytes")
    require(re.fullmatch("[0-9a-f]{40}", args.revision), "candidate revision")
    meta.update(revision=args.revision, baseline_worker=digest(args.baseline.read_bytes()),
                candidate_worker=digest(args.candidate.read_bytes()))
    if args.ladder:
        meta["memory_ladder"] = list(LADDER)
    require(bool(args.preview) == bool(args.preview_revision), "missing preview worker or revision")
    if args.preview:
        require(re.fullmatch("[0-9a-f]{40}", args.preview_revision), "preview revision")
        meta.update(preview_worker=digest(args.preview.read_bytes()), preview_revision=args.preview_revision)
    args.private.mkdir(mode=0o700)
    workers = {"baseline": args.baseline, "preview": args.preview}
    with (args.private / "runs.jsonl").open("x") as sink:
        print(json.dumps(meta, sort_keys=True, separators=(",", ":")), file=sink, flush=True)
        for n, trial in enumerate(design(args.ladder, bool(args.preview)), 1):
            if args.stop_before and time.time() >= args.stop_before:
                print("end of assigned window", file=sys.stderr)
                break
            worker = workers.get(trial["arm"], args.candidate)
            case = selected[trial["case"]]
            row = attempt(worker, args.store, case, args.private / str(n), trial, meta["expected_triples"])
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=sink, flush=True)
            print(n, case.key, trial["arm"], trial["scheduler"], trial["budget_mib"], row["status"],
                  row.get("typed") == answers[case.key], file=sys.stderr, flush=True)


def plan_check(plan, bound):
    position = plan["position"]
    early = position == "bound"
    fields = {"position", "order", "steps", "out"}
    if position == "pair":
        if "selection_resumed" in plan:
            fields.add("selection_resumed")
        resumed = plan.get("selection_resumed", 0)
        require(bound and set(plan) == fields | set(PAIR_FIELDS), "unrequested fusion")
        require(sorted(plan["order"]) == [0, 1] and plan["steps"] == [[1, plan["out"]]],
                "incomplete fused order")
        require(all(type(plan[k]) is int and plan[k] >= 0 for k in (*PAIR_FIELDS, "out"))
                and plan["selection_tests"] >= plan["out"]
                and plan["selection_template_bytes"] >= 24
                and plan["selection_template_bytes"] % 8 == 0
                and plan["selection_batch_bytes"] % 8 == 0, "invalid fused counters")
        require(type(resumed) is int and 0 <= resumed <= plan["selection_prefixes"],
                "invalid resumed prefix count")
        if plan["selection_prefixes"] > resumed:
            require(plan["selection_batch_bytes"] >= 24, "missing batch capacity")
        else:
            require(plan["selection_batch_bytes"] == 0, "charged an unconsumed batch")
        if not plan["selection_prefixes"]:
            require(plan["selection_tests"] == 0, "tests on empty prefix")
        return
    if early:
        fields |= {"selection_in", "selection_kept", "selection_bytes"}
    if position == "lookahead":
        fields |= {"selection_probes", "selection_choices"}
        require(1 <= plan["selection_choices"] <= 7
                and plan["selection_choices"] <= plan["selection_probes"] <= 256,
                "invalid witness counters")
    require(set(plan) == fields and position in ("late", "bound", "stream", "lookahead")
            and (position in ("late", "stream") or bound), "invalid selection position")
    require(sorted(plan["order"]) == list(range(len(plan["steps"]))), "incomplete join order")
    require(type(plan["out"]) is int and plan["out"] >= 0 and plan["steps"], "invalid output rows")
    prev = 1
    for rows_in, rows_out in plan["steps"]:
        require(all(type(n) is int and n >= 0 for n in (rows_in, rows_out)), "invalid step")
        if rows_in != prev:
            require(early and prev == plan["selection_in"] and rows_in == plan["selection_kept"],
                    "unexplained prefix compaction")
        prev = rows_out
    if early:
        require(0 <= plan["selection_kept"] <= plan["selection_in"]
                and plan["selection_bytes"] >= plan["selection_in"] * 8
                and plan["selection_bytes"] % 8 == 0, "invalid compaction")
    if early and plan["selection_kept"] == 0:
        require(plan["out"] == 0 and plan["selection_in"] == prev, "invalid empty prefix")
    else:
        require(plan["out"] <= prev if position == "late" else plan["out"] == prev,
                "inconsistent final rows")


def verify(path):
    answers, meta = oracle()
    head, *rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    pair = "preview_worker" in head
    if pair:
        require(re.fullmatch("[0-9a-f]{40}", head["preview_revision"])
                and re.fullmatch("[0-9a-f]{64}", head["preview_worker"]), "invalid preview provenance")
        meta.update(preview_worker=head["preview_worker"], preview_revision=head["preview_revision"])
    ladder = "memory_ladder" in head
    if ladder:
        meta["memory_ladder"] = list(LADDER)
    require(set(head) == set(meta) | {"revision", "baseline_worker", "candidate_worker"}
            and all(head[k] == v for k, v in meta.items()), "unexpected measurement protocol")
    require(re.fullmatch("[0-9a-f]{40}", head["revision"])
            and all(re.fullmatch("[0-9a-f]{64}", value) for value in
                    (*head["queries"].values(), head["baseline_worker"], head["candidate_worker"])),
            "invalid provenance")
    expected = list(design(ladder, pair))
    require(len(rows) == len(expected), "missing attempts")
    ordered, plans, outcomes = {}, {}, Counter()
    for row, trial in zip(rows, expected):
        key, arm, cap = trial["case"], trial["arm"], trial["budget_mib"]
        complete = row["status"] == "ok"
        schema = set(trial) | {"status", "exit", "leftovers", "plans", "ledger"}
        if complete:
            schema |= {"typed", "ordered"}
        require(set(row) == schema and all(row[k] == v for k, v in trial.items()), "schedule mismatch")
        require(row["exit"] == row["leftovers"] == 0 and row["plans"] is not None,
                f"{key} worker or cleanup failure")
        require(row["status"] in ("ok", "memory_limit", "timeout"), f"{key} unexpected status")
        ledger = dict(zip(COLUMNS, row["ledger"], strict=True))
        validate(ledger, 1, cap)
        for plan in row["plans"]:
            plan_check(plan, arm in ("preview", "bound"))
            require(plan["position"] != "pair" or (pair and arm == "bound" and key == PAIR_PRIMARY),
                    "unexpected fusion")
        if complete:
            require(row["typed"] == answers[key], f"{key} wrong bag")
            require(re.fullmatch("[0-9a-f]{64}", row["ordered"])
                    and ordered.setdefault(key, row["ordered"]) == row["ordered"],
                    f"{key} changed reply order")
            require(len(row["plans"]) == 1, f"{key} missing selection")
            plan = row["plans"][0]
            require(plans.setdefault(key, plan["order"]) == plan["order"], f"{key} changed BGP order")
            if pair and key == PAIR_PRIMARY and arm == "bound":
                require(plan["position"] == "pair", "missing fused selection")
            elif key in CONTROLS:
                require(plan["position"] == "stream", f"{key} changed existing selection")
            elif arm not in ("bound", "preview"):
                require(plan["position"] == "late", f"{key} baseline selection")
            elif pair:
                require(plan["position"] == "lookahead", f"{key} changed preview route")
        outcomes[trial["scheduler"], cap, arm, row["status"]] += 1
    return outcomes


def logical_tests(control, plan):
    """Infer predicate calls from equal unfiltered prefixes in the four selected plans."""
    if plan["position"] == "late":
        return plan["steps"][-1][1]
    if plan["position"] == "bound":
        return plan["selection_in"]
    require(plan["position"] == "lookahead" and plan["order"] == control["order"],
            "missing matched producer")
    # After the producer, every remaining step except the last was a choice.
    i = len(plan["steps"]) - plan["selection_choices"] - 2
    require(i >= 0 and control["steps"][:i] == plan["steps"][:i]
            and control["steps"][i][0] == plan["steps"][i][0]
            and control["steps"][i][1] >= plan["steps"][i][1], "changed unfiltered prefix")
    return control["steps"][i][1]


def compare(first, second, ladder):
    """Verify the common control, replies and order, then derive the public tables."""
    binaries, workers, answers, baseline, effects, complete = set(), {}, {}, {}, {}, Counter()
    for stage, path in (("compaction", first), ("preview", second), ("ladder", ladder)):
        verify(path)
        head, *rows = map(json.loads, path.read_bytes().splitlines())
        require(("memory_ladder" in head) == (stage == "ladder"), "unexpected schedule")
        binaries.add(head["baseline_worker"])
        workers[stage] = head["revision"], head["candidate_worker"]
        for row in rows:
            if row["status"] != "ok":
                continue
            key = row["case"]
            plan, = row["plans"]
            answer = row["typed"], row["ordered"], plan["order"]
            require(answers.setdefault(key, answer) == answer, f"{key} changed across panels")
            arm = row["arm"]
            cap = row["budget_mib"]
            if key in PRIMARY and stage != "compaction" and row["scheduler"] == "default":
                complete[key, cap, arm] += 1
            if cap != 1024:
                continue
            if arm != "bound":
                require(baseline.setdefault(key, plan) == plan, f"{key} changed baseline")
            budget = dict(zip(COLUMNS, row["ledger"], strict=True))
            tests = logical_tests(baseline[key], plan) if key in PRIMARY else None
            work = (plan["position"], sum(step[1] for step in plan["steps"]),
                    budget["peak_reserved_bytes"], tests, plan.get("selection_probes"),
                    plan.get("selection_choices"))
            variable = key in PRIMARY and arm == "bound"
            effect = (key, stage if variable else "control", row["scheduler"])
            require(effects.setdefault(effect, work) == work, f"{key} inconsistent 1 GiB work")
    require(len(binaries) == 1 and workers["ladder"] == workers["preview"]
            and all(x != y for x, y in zip(workers["compaction"], workers["preview"])),
            "expected one control and two different candidates")
    require(all(complete[key, 96, "bound"] == 2 for key in PRIMARY), "ladder prerequisite failed")
    return effects, complete


def report(first, second, ladder):
    effects, complete = compare(first, second, ladder)
    print("key revision scheduler position step_rows peak_bytes inferred_tests probes choices")
    for condition, counts in sorted(effects.items()):
        print(*condition, *counts)
    print("key arm matched_replies_at_mib", 1024, 128, 96, *LADDER)
    for key in PRIMARY:
        for arm in ARM:
            print(key, arm, *(complete[key, m, arm] for m in (1024, 128, 96, *LADDER)))


def pair_comparison(reference_panel, paired_panel):
    """Check both workers and the previous physical plans, including the consumed prefix."""
    verify(reference_panel)
    verify(paired_panel)
    reference_head, *reference_rows = map(json.loads, reference_panel.read_bytes().splitlines())
    head, *rows = map(json.loads, paired_panel.read_bytes().splitlines())
    require(head["baseline_worker"] == reference_head["baseline_worker"]
            and head["preview_revision"] == reference_head["revision"]
            and head["preview_worker"] == reference_head["candidate_worker"]
            and head["candidate_worker"] != head["preview_worker"], "unmatched controls")
    reference_plans, observations = {}, Counter()
    for row in reference_rows:
        if row["status"] == "ok" and row["budget_mib"] == 1024 and row["scheduler"] == "default":
            reference_plans[row["case"], row["arm"]] = row
    for row in rows:
        key, arm, cap = row["case"], row["arm"], row["budget_mib"]
        budget = dict(zip(COLUMNS, row["ledger"], strict=True))
        if key == PAIR_PRIMARY:
            observations[cap, arm, row["status"], budget["peak_reserved_bytes"]] += 1
        if row["status"] != "ok":
            continue
        old = reference_plans[key, "bound" if arm in ("preview", "bound") else "baseline"]
        prior, = old["plans"]
        plan, = row["plans"]
        require(row["ordered"] == old["ordered"] and plan["order"] == prior["order"],
                f"{key} changed ordered reply or join order")
        if key == PAIR_PRIMARY and arm == "bound":
            require(plan["selection_prefixes"] == prior["steps"][0][1]
                    and plan["out"] == prior["out"], "changed fused counts")
        else:
            require(plan == prior, f"{key} unexpected plan change")
    return observations


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("capture")
    for name in ("source", "store", "baseline", "candidate", "private"):
        run.add_argument(name, type=Path)
    run.add_argument("--revision", required=True)
    variant = run.add_mutually_exclusive_group()
    variant.add_argument("--ladder", action="store_true", help="lower-memory follow-up on the four primaries")
    variant.add_argument("--preview", type=Path, help="additional enabled preview worker for the two-step panel")
    run.add_argument("--preview-revision")
    run.add_argument("--stop-before", type=float, help="latest launch in Unix seconds")
    commands.add_parser("verify").add_argument("file", type=Path)
    pair = commands.add_parser("compare")
    for name in ("first", "second", "ladder"):
        pair.add_argument(name, type=Path)
    fused = commands.add_parser("pair")
    fused.add_argument("reference", type=Path)
    fused.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.command == "capture":
        capture(args)
    elif args.command == "pair":
        print("budget_mib arm status peak_bytes trials")
        for condition, count in sorted(pair_comparison(args.reference, args.file).items()):
            print(*condition, count)
    elif args.command == "compare":
        report(args.first, args.second, args.ladder)
    else:
        for condition, count in sorted(verify(args.file).items()):
            print(*condition, count)
