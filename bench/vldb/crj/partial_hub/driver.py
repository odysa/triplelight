"""One fresh, untimed embedded worker per cell. Never publish raw IDs, query text, plans or replies."""
from argparse import Namespace
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from ...wdbench.budget_report import records
from .cases import digest, require
from .evidence import dispatch, gate_control, gate_partial, replay

ROWS, BYTES = 1_000_000, 512 << 20


def arms(case):
    sides = ("forward", "reverse") if case.direction == "both" else (case.direction,)
    return ("default", "paired", "closure-paired", *sides, *("partial-" + d for d in sides))


def read_frame(stream, case, triples):
    from run import check_body
    from worker import PIPE_STATUSES

    require(stream.readline(80) == f"ready {triples}\n".encode(), "wrong graph")
    status, ns, rows, size = stream.readline(128).decode("ascii").split()
    rows, size = int(rows), int(size)
    require(status in PIPE_STATUSES and min(int(ns), rows, size) >= 0 and size <= BYTES and
            (status == "ok") == bool(size), "invalid worker")
    body = stream.read(size)
    require(len(body) == size and not stream.read(), "invalid reply length")
    if not body:
        return dict(status=status, match=False)
    parsed = check_body(body, case.variables, ROWS, rows)
    return dict(**parsed, match=parsed.get("typed") == case.expected, ordered_sha256=digest(body))


def diagnostics(folder, row, arm, trace, budget, goal_active):
    try:
        entries = [dispatch(json.loads(line)) for line in (folder / "dispatch").read_bytes().splitlines()]
        row["dispatch"] = entries
        row["membership_lines"] = sum(b" access=path-membership " in line
                                      for line in (folder / "plan").read_bytes().splitlines())
        if trace and arm.startswith("partial-"):
            data = (folder / "trace").read_bytes()
            row["trace_sha256"] = digest(data)
            ready = [x for x in entries if x["strategy"] == arm and x["reason"] == "eligible"
                     and not x["trace_omitted"]]
            tapes = list(map(json.loads, data.splitlines()))
            row["checked"] = [replay(t, m, goal_active=goal_active)
                              for t, m in zip(tapes, ready, strict=True)]
    except (ValueError, KeyError, TypeError, OSError, IndexError):
        row["issues"].append("diagnostics")
    try:
        row["memory"], = records(folder / "memory", 1, row["cap_mib"])
    except (OSError, ValueError, KeyError, TypeError):
        if budget or (folder / "memory").stat().st_size:
            row["issues"].append("budget")


def attempt(args, case, triples, arm, cap):
    from worker import worker_env
    result = dict(case=case.key, arm=arm, cap_mib=cap, status="worker_error", match=False, issues=[])
    command = [args.ids, args.store, "1024", "60", str(cap), str(ROWS), str(BYTES)]
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as reply:
        folder = Path(tmp)
        for file in ("dispatch", "memory", "trace"):
            (folder / file).touch(mode=0o600, exist_ok=False)
        scratch = folder / "scratch"
        scratch.mkdir()
        env = worker_env(Namespace(trace_plan=True, isolate_policies=True, memory_log=folder / "memory"))
        env.update(TRIPLELIGHT_SCRATCH_DIR=str(scratch), RAYON_NUM_THREADS="2")
        if arm != "default":
            env.update(TL_CRJ=arm, TL_CRJ_LOG=str(folder / "dispatch"))
            if args.trace:
                env["TL_CRJ_TRACE"] = str(folder / "trace")
        with (folder / "plan").open("xb") as error:
            try:
                proc = subprocess.run(command, input=case.query + b"\n", stdout=reply, stderr=error,
                                      env=env, timeout=75)
                result["exit"] = proc.returncode
                if proc.returncode == 0:
                    reply.seek(0)
                    result.update(read_frame(reply, case, triples))
            except subprocess.TimeoutExpired:
                result.update(status="supervisor_timeout")
            except (ValueError, OSError, KeyError, TypeError):
                result.update(status="protocol_error")
        if any(scratch.iterdir()):
            result["issues"].append("scratch")
        diagnostics(folder, result, arm, args.trace, args.require_budget, case.goal_active)
    return result


def pressure(row):
    """A failed request and a successful retry can both lack the requested strategy's work."""
    if row.get("status") == "memory_limit" and not row["match"]:
        return "memory_limit"
    own = [d for d in row.get("dispatch", []) if d["strategy"] == row["arm"]]
    if (len(own) == 1 and own[0]["reason"] == "capacity" and
            own[0]["eligible"] is True and own[0]["fallback"] is True):
        return "capacity_fallback"
    return None


def validate(case, rows, n, h, trace):
    """Only like-direction accepted batches count. Whole-frontier seals never count as partial."""
    issues = []
    selected = {}
    for row in rows:
        arm = row["arm"]
        observed = [d for d in row.get("dispatch", []) if d["strategy"] == arm]
        accepted = [d for d in observed if d["reason"] == "eligible" and d["eligible"] and not d["fallback"]]
        if row["match"] and len(observed) == len(accepted) == 1:
            selected[arm] = accepted[0]
        if (case.control == "gates" and arm == case.direction and row["match"]
                and arm not in selected and pressure(row) is None):
            issues.append("unconfirmed_control")
        if not row["match"] or not arm.startswith("partial-"):
            continue
        if case.control in ("divergent", "constant"):
            reason = "fixed" if case.control == "constant" else "mixed_goal"
            if accepted or not any(d["reason"] == reason and not d["eligible"] and
                                   not d["fallback"] for d in observed):
                issues.append("wrong_preflight")
        elif case.direction != "both" and pressure(row) is None:
            if arm not in selected:
                issues.append("unconfirmed_dispatch")
            elif trace and len(row.get("checked", [])) != 1:
                issues.append("missing_proof")
            elif case.control == "pending" and not (selected[arm]["pending_skips"] and
                                                     selected[arm]["positive_after_skip"]):
                issues.append("missing_pending_positive")
            elif case.control == "positive" and selected[arm]["skipped_vertices"]:
                issues.append("skipped_positive")
    if case.control == "gates":
        # A declined arm never supplies a full event count. Still check the
        # accepted peer, even when an unrelated paired control also refused.
        if not {case.direction, "partial-" + case.direction} <= {row["arm"] for row in rows}:
            issues.append("missing_gate_arm")
        plain, partial = selected.get(case.direction), selected.get("partial-" + case.direction)
        if ((plain is not None and not gate_control(n, h, plain)) or
                (partial is not None and not gate_partial(n, h, partial))):
            issues.append("gate_accounting")
    return issues


def summarize(report):
    rows = report["samples"]
    report["pressure"] = [[r["case"], r["cap_mib"], r["arm"], reason]
                          for r in rows if (reason := pressure(r)) is not None]
    report.update(statuses=Counter(r["status"] for r in rows), matches=sum(r["match"] for r in rows),
                  candidate_markers=Counter(d["reason"] for r in rows if r["arm"].startswith("partial-")
                      for d in r.get("dispatch", []) if d["strategy"] == r["arm"]))
    report["activations"] = Counter(
        "skipped_with_pending" if d["pending_skips"] else "skipped_only" if d["skipped_vertices"] else "no_skip"
        for r in rows if r["arm"].startswith("partial-") and r["match"]
        for d in r.get("dispatch", []) if d["strategy"] == r["arm"] and d["reason"] == "eligible"
        and d["eligible"] and not d["fallback"] and not r["issues"])
    report["clean"] = bool(rows) and not report["issues"] and not report["pressure"] and all(
        r["match"] and not r["issues"] and (not report["require_budget"] or "memory" in r) for r in rows)
    return report


def collect(args, triples, cases, graph_sha):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wdbench"))
    selected = [c for c in cases if not args.only or c.control in args.only or c.key in args.only]
    require(selected and not set(args.only) - {v for c in selected for v in (c.key, c.control)},
            "unknown case or family")
    require(not args.wd or not args.trace, "real control uses aggregate dispatch only")
    report = dict(format="partial-hub-v1", worker_sha256=digest(args.ids.read_bytes()),
                  manifest_sha256=digest((args.store / "MANIFEST").read_bytes()), graph_sha256=graph_sha,
                  triples=triples, synthetic=None if args.wd else dict(n=args.n, h=args.h), trace=args.trace,
                  require_budget=args.require_budget, max_rows=ROWS, max_bytes=BYTES, cache_mib=1024,
                  timeout_s=60, supervisor_s=75, threads=2, cases={}, samples=[], issues=[])
    for case in selected:
        report["cases"][case.key] = dict(query_sha256=digest(case.query), expected=case.expected,
                                         control=case.control, direction=case.direction,
                                         goal_active=case.goal_active)
        for cap in args.caps:
            batch = [attempt(args, case, triples, arm, cap) for arm in arms(case)]
            report["samples"].extend(batch)
            for issue in validate(case, batch, args.n, args.h, args.trace):
                report["issues"].append([case.key, cap, issue])
    return summarize(report)
