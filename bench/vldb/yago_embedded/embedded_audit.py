"""Reconstruct the two-by-two-by-two policy blocks and independently verify every worker entity."""

from hashlib import sha256

from embedded_packet import FROZEN, MODES, executions, original, plan, require, selections, slots
from audit import meter, replay, verify_resources
from peers import sha, uint
from protocol import typed
from worker import PIPE_STATUSES


def response(row, spec, mode, bodies, cache, traced):
    status = row["status"]
    if status == "unattempted":
        require(row["cause"] and not ({"wire_sha256", "typed", "wall_ns", "decisions"} & row.keys()), "phantom slot")
        return
    require(uint(row["wall_ns"], 1) and row["start"] == 1, "missing worker time or hidden retry")
    require(("decisions" in row) == traced, "mixed timing and diagnostic run")
    for name, decisions in row.get("decisions", {}).items():
        require(name in {"TL_REPR_LOG", "TL_CRJ_LOG"} and decisions, "unregistered diagnostic")
        for decision in decisions:
            if name == "TL_REPR_LOG":
                require(decision["schema"] == "repr-1" and decision["operator"] and decision["reason"]
                        and decision["shape"] and decision["outcome"], "invalid planner trace")
            else:
                require(decision["v"] == 1 and decision["strategy"] and decision["reason"], "invalid CRJ trace")
    if row.get("aborted"):
        require(status in ("client_timeout", "transport_error", "oversized_bytes") and "wire_sha256" not in row
                and "typed" not in row, "aborted response credited")
        return
    ns = row[f"{mode}_ns"]
    require(uint(ns, 1) and ns <= row["wall_ns"], "invalid engine clock")
    if "wire_sha256" not in row:
        require(status in PIPE_STATUSES - {"ok"} and "typed" not in row, "missing typed response")
        return
    wire = row["wire_sha256"]
    raw = bodies[wire].encode()
    require(len(raw) == row["bytes"] <= 32 << 20 and sha256(raw).hexdigest() == wire, "entity changed")
    key = wire, row["label"], tuple(spec["typed"])
    if key not in cache:
        cache[key] = typed(raw, spec, False)
    proof = cache[key]
    require(proof["status"] == status and proof.get("typed") == row.get("typed"), "different typed result")
    if "typed" in proof:
        reported = row["id_rows" if mode == "ids" else "owned_rows"]
        require(proof["typed"][0] == reported <= 50_000, "worker cardinality differs")


def audit(data):
    result = {}
    cache = {}
    with replay(data) as (header, take):
        require(all(header[k] == value for k, value in plan().items()) and all(
            sha(header[k]) for k in ("binary", "code", "packet", "boot")), "different embedded campaign")
        require(set(header["workers"]) == {"revision", *(f"wdbench-{k}" for k in MODES)} and
                all(sha(v) for v in header["workers"].values()) and
                header["workers"]["revision"] == sha256((header["revision"] + "\n").encode()).hexdigest(),
                "worker revision")
        for scale in FROZEN:
            _, specs, _ = selections(scale)
            build = take("build", scale=scale)
            good = build["blocked"] is None
            verify_resources(build["metrics"], "candidate", good)
            if good:
                require(build["metrics"]["snapshot"] == original(scale), "store mismatch")
            result[scale] = []
            for tag in executions(scale):
                take("start", **tag, scale=scale)
                traced, stopped = tag["stage"] == 2, not good
                received = []
                for i, (phase, name) in enumerate(slots(specs, traced)):
                    r = take("answer", rank=i, phase=phase, label=name)
                    require(not stopped or r["status"] == "unattempted", "work after abort")
                    response(r, specs[name], tag["mode"], data["bodies"], cache, traced)
                    received.append(r)
                    stopped |= bool(r.get("aborted")) or r["status"] == "unattempted"
                done = take("finish", **tag, scale=scale)
                require(not stopped or done["blocked"], "hidden worker error")
                if not done["blocked"]:
                    stats = done["metrics"]
                    meter(stats["scratch"], build["metrics"]["store"]["allocated"])
                    require(stats["exit"] == 0 and uint(stats["peak_rss"], 1)
                            and uint(stats["startup_ns"], 1) and all(uint(stats[k]) for k in ("user_us", "system_us"))
                            and sum(r["wall_ns"] for r in received) + stats["startup_ns"] <= stats["elapsed_ns"],
                            "worker resource accounting")
                result[scale].append((tag, received, done))
    return result
