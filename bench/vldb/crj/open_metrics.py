"""Check executor diagnostics against independent HDT or synthetic work."""


ORBIT_PLANS = ("chain", "cover", "recover", "reciprocal", "orbit")
ORBIT_TAGS = tuple("open-" + plan for plan in ORBIT_PLANS)
TRANSPOSE_PLANS = ("transpose", "selective", "hybrid")
TRANSPOSE_TAGS = tuple("open-" + plan for plan in TRANSPOSE_PLANS)
COUNT_PLANS = ("count", "pivot", "lazy", "compact", *ORBIT_PLANS, *TRANSPOSE_PLANS)
PLANS = ("witness", "overlap", *COUNT_PLANS)


def check_orbit_budget(event, answer, memory_mib):
    """A physical refusal must obey the same probe and reservation caps."""
    minimum = event["chain_roots"] + int(bool(event["cover_roots"] or event["partial_roots"]))
    if (event["orbit_probes"] > 16 * answer["step"]
            or event["orbit_extensions"] > answer["step"] or event["orbit_attempts"] < minimum
            or not 0 < event["orbit_bytes"] <= 512
            or event["orbit_bytes"] + event.get("pivot_bytes", 0) > memory_mib << 20):
        raise ValueError("orbit allowance or reservation exceeded")


def check_orbit(event, answer):
    """Compare the covered roots' logical posting sizes to independent full BFS."""
    work = answer["work"]
    names = ("active_rows", "max_active", "pivot_values", "residual_values")
    if any(event["logical_" + name] != work[name] for name in names):
        raise ValueError("incorrect logical posting volume")
    if any(event.get(name, 0) > work[name] for name in names):
        raise ValueError("physical postings exceed logical volume")
    chain, cover, shared, compact = (event[k + "_roots"] for k in ("chain", "cover", "reciprocal", "compact"))
    plan = event["strategy"]
    missing, partial = event["recovered_roots"], event["partial_roots"]
    if (chain + cover + shared + compact != answer["overlap"]
            or missing not in (0, 1) or missing and (not cover or shared or plan not in ("open-recover", "open-orbit"))
            or cover and (cover + missing != answer["overlap"] or partial)
            or partial and (partial >= answer["overlap"] or plan != "open-cover" and partial + 1 == answer["overlap"])
            or (cover or partial) and plan not in ("open-cover", "open-recover", "open-orbit")
            or shared and plan not in ("open-reciprocal", "open-orbit")
            or chain and plan == "open-reciprocal"):
        raise ValueError("overlap coverage or ablation drift")
    if compact:
        if (event["active_rows"] < compact or event["max_active"] * 16 > event["pivot_bytes"]
                or event["shifted"] > answer["step"] * 64
                or event["membership_seeks"] > event["residual_values"]
                or event["induced_seeks"] < event["active_rows"]):
            raise ValueError("invalid compact fallback work")
    elif any(name in event for name in (*names, "pivot_bytes", "shifted", "induced_seeks", "membership_seeks")):
        raise ValueError("unexpected compact traversal")
    if not shared and event.get("pivot_values", 0) + chain + cover != work["pivot_values"]:
        raise ValueError("a functional root must have a singleton pivot")


def check_projection(event, answer, memory_mib):
    """A first pass counts the entire table or stops at the first oversize posting."""
    passes, probes = event["transpose_passes"], event["transpose_probes"]
    keys, edges = event["transpose_keys"], event["transpose_edges"]
    scratch = event["transpose_bytes"]
    frontier = event.get("transpose_frontier", 0)
    m = answer["step"]
    if (passes > 2 or not keys <= edges <= m or not 1 <= probes <= 1 + passes * (2*m + 1) + 2*keys + edges
            or not passes and (keys or probes != 1)
            or scratch > min(memory_mib << 19, 65536 * 16)
            or scratch + frontier > memory_mib << 20
            or scratch != (16 * edges if passes == 2 else 0)
            or event["transpose_declined"] == (event["strategy"] == "open-transpose")):
        raise ValueError("projection probe budget, reservation or strategy drift")
    if not event["transpose_declined"]:
        if (passes != 1 + int(edges > 0) or event["induced_seeks"] != 0
                or event["pivot_bytes"] != frontier or event["fallback"]
                or not event["active_rows"] - answer["overlap"] <= event["transpose_visits"] <= 16*m):
            raise ValueError("incorrect projected traversal")
        if "projection" in answer and answer["projection"] != dict(keys=keys, edges=edges):
            raise ValueError("incorrect projection size")


def check_event(event, answer, memory_mib):
    n = answer["rows"]
    strategy = event["strategy"]
    if strategy not in ("open-lower", "open-empty", "open-witness", "open-count",
                        "open-pivot", "open-lazy", "open-compact", "open-transpose", *ORBIT_TAGS):
        raise ValueError("unknown sequence diagnostic")
    if any((type(value) is not int or value < 0)
           for key, value in event.items() if key not in ("strategy", "fallback", "pivot_declined", "transpose_declined")):
        raise ValueError("invalid numerical counter")
    if event["suffix_edges"] != answer["suffix"] or event.get("lower_rows", 0) > n:
        raise ValueError("invalid certificate")
    # Accept the earlier reference format and replay against the
    # independently instrumented BFS whenever its work record is supplied.
    work = answer.get("work", {})
    if "lower_rows" in event and "lower_rows" in work and event["lower_rows"] != work["lower_rows"]:
        raise ValueError("incorrect direct lower bound")
    if any(type(event[key]) is not bool for key in ("fallback", "pivot_declined", "transpose_declined") if key in event):
        raise ValueError("invalid fallback markers")
    if strategy == "open-transpose" or "transpose_declined" in event:
        check_projection(event, answer, memory_mib)
    if strategy in ORBIT_TAGS or "orbit_bytes" in event:
        check_orbit_budget(event, answer, memory_mib)
    if event.get("fallback"):
        if event.get("rows", 0) != 0 or event.get("multiplicity", 0) != 0:
            raise ValueError("partial result from a refused operator")
        return
    if strategy == "open-lower":
        if "lower_rows" not in event:
            raise ValueError("missing lower bound")
        return
    if strategy in ("open-witness", "open-empty"):
        if event["rows"] != n or (strategy == "open-empty" and answer["overlap"]):
            raise ValueError("incorrect replay size or false disjointness")
        fields = ("witnesses",) if strategy == "open-witness" else ()
    else:
        if (event["rows"] != 1 or event["multiplicity"] != n
                or event["overlap_keys"] != answer["overlap"]):
            raise ValueError("incorrect aggregate or overlap")
        if strategy in ORBIT_TAGS:
            check_orbit(event, answer)
            return
        if strategy == "open-count":
            fields = ("visited",)
        elif strategy in ("open-pivot", "open-lazy", "open-compact", "open-transpose"):
            fields = ("active_rows", "pivot_values", "residual_values")
            if (event["membership_seeks"] > event["residual_values"]
                    or not 0 <= event["pivot_bytes"] <= memory_mib << 20
                    or (event["active_rows"] and not event["pivot_bytes"])):
                raise ValueError("invalid pivot work or reservation")
            if strategy in ("open-lazy", "open-compact", "open-transpose"):
                fields += ("max_active",)
                if strategy in ("open-compact", "open-transpose") and (event["shifted"] > answer["step"] * 64
                        or event["pivot_bytes"] < event["max_active"] * 16):
                    raise ValueError("invalid compact work or reservation")
                if strategy != "open-transpose" and event["induced_seeks"] < event["active_rows"]:
                    raise ValueError("insufficient induced searches")
            elif "step_keys" in answer:
                if event["step_keys"] != answer["step_keys"]:
                    raise ValueError("wrong synthetic step target domain")
            elif event["step_keys"] < answer["step_shared_objects"]:
                raise ValueError("incomplete step target domain")
    if work and any(event[field] != work[field] for field in fields):
        raise ValueError("disagreement with independent traversal")


def check_trace(plan, events, answer, memory_mib, *, aggregate, completed):
    """Validate strategy attribution as well as the arithmetic of every attempt."""
    if not events:
        if plan != "off" and completed:
            raise ValueError("no sequence diagnostics on a complete answer")
        return
    if plan not in PLANS:
        raise ValueError("unexpected open path operator")
    for event in events:
        if (event.get("v") != 1 or "elapsed_ns" not in event or "rows" not in event
                or event.get("strategy") != "open-lower" and "fallback" not in event):
            raise ValueError("invalid sequence diagnostics")
        try:
            check_event(event, answer, memory_mib)
        except KeyError as exc:
            raise ValueError(f"incomplete sequence diagnostic or oracle, missing {exc}") from exc
    if aggregate and plan in COUNT_PLANS:
        scalar, *events = events
        if (plan in TRANSPOSE_PLANS) != ("transpose_declined" in scalar):
            raise ValueError("missing or misplaced projection counters")
        if plan in TRANSPOSE_PLANS:
            skipped = plan != "transpose" and (answer["step"] < 256 or answer["suffix"] * 64 < answer["step"])
            if skipped != (scalar["transpose_passes"] == 0):
                raise ValueError("wrong projection admission")
            if not scalar["transpose_declined"]:
                if plan != "transpose" and scalar["transpose_edges"] * 16 > answer["step"]:
                    raise ValueError("dense projection admitted")
                plan = "transpose"
            else:
                plan = "orbit" if plan == "hybrid" else "compact"
        if (plan in ORBIT_PLANS) != ("orbit_bytes" in scalar):
            raise ValueError("missing or misplaced orbit counters")
        declines = plan != "count" and scalar["strategy"] == "open-count"
        if (scalar["strategy"] not in ("open-count", "open-" + plan)
                or scalar.get("pivot_declined") is not declines):
            raise ValueError("wrong count plan or decline marker")
        if not scalar["fallback"]:
            if events:
                raise ValueError("row operator ran after scalar completion")
            return
        if not events:
            return
    if len(events) != 1:
        raise ValueError("wrong number of row attempts")
    row = events[0]
    if plan == "witness":
        allowed = ("open-witness",)
    elif answer["overlap"]:
        allowed = ("open-lower", "open-witness")
    else:
        allowed = ("open-empty",)
    if row["strategy"] not in allowed or (row["strategy"] == "open-lower" and completed):
        raise ValueError("wrong row plan or completed a rejected lower bound")


def check_sample(sample, case, manifest):
    """Check an open-counts receipt, keeping private work out of timed samples."""
    active = sample["arm"].startswith("open-") and manifest["diagnostics"]
    if active != ("open_stats" in sample):
        raise ValueError("missing or unexpected sequence counters")
    events = sample.get("open_stats", [])
    if active:
        check_trace(sample["arm"].removeprefix("open-"), events, case["expected"],
                    manifest["memory_mib"], aggregate=True, completed=sample["status"] == "ok")
    return events
