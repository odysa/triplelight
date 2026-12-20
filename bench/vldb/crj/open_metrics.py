"""Check executor diagnostics against independent HDT or synthetic work."""


def check_event(event, answer, memory_mib):
    n = answer["rows"]
    strategy = event["strategy"]
    if strategy not in ("open-lower", "open-empty", "open-witness", "open-count",
                        "open-pivot", "open-lazy", "open-compact"):
        raise ValueError("unknown sequence diagnostic")
    if any((type(value) is not int or value < 0)
           for key, value in event.items() if key not in ("strategy", "fallback", "pivot_declined")):
        raise ValueError("invalid numerical counter")
    if event["suffix_edges"] != answer["suffix"] or event.get("lower_rows", 0) > n:
        raise ValueError("invalid certificate")
    # Accept the earlier reference format and replay against the
    # independently instrumented BFS whenever its work record is supplied.
    work = answer.get("work", {})
    if "lower_rows" in event and "lower_rows" in work and event["lower_rows"] != work["lower_rows"]:
        raise ValueError("incorrect direct lower bound")
    if event.get("fallback"):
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
        if strategy == "open-count":
            fields = ("visited",)
        elif strategy in ("open-pivot", "open-lazy", "open-compact"):
            fields = ("active_rows", "pivot_values", "residual_values")
            if (event["membership_seeks"] > event["residual_values"]
                    or not 0 <= event["pivot_bytes"] <= memory_mib << 20
                    or (event["active_rows"] and not event["pivot_bytes"])):
                raise ValueError("invalid pivot work or reservation")
            if strategy in ("open-lazy", "open-compact"):
                fields += ("max_active",)
                if strategy == "open-compact" and (event["shifted"] > answer["step"] * 64
                        or event["pivot_bytes"] < event["max_active"] * 16):
                    raise ValueError("invalid compact work or reservation")
                if event["induced_seeks"] < event["active_rows"]:
                    raise ValueError("insufficient induced searches")
            elif "step_keys" in answer:
                if event["step_keys"] != answer["step_keys"]:
                    raise ValueError("wrong synthetic step target domain")
            elif event["step_keys"] < answer["step_shared_objects"]:
                raise ValueError("incomplete step target domain")
    if work and any(event[field] != work[field] for field in fields):
        raise ValueError("disagreement with independent traversal")
