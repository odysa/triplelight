"""Replay private scalar responses, worker budgets, projection events and RSS samples."""

from collections import Counter
import json
import re

from audit_pack import uint
from budget_report import validate
from factor_compressed import DEFER_FIELDS, LIVE_FIELDS, ROOT_FIELDS, inspect, telemetry
from factor_compressed_check import projection, selection
from factor_follow_panel import coupled
from factor_panel import LIMITS, WORK, expected_document
from factor_race_report import probes
from factor_scope import digest, require
from factor_verified import EXTRA_FIELDS
from run import unique_object
from worker import PIPE_STATUSES

ABORTS = {"client_timeout", "transport_error", "scratch_limit", "startup_failure", "startup_timeout"}
MAX_COUNT = (1 << 64) - 1
DESCRIPTOR_REFUSAL = re.compile(rb"plan_trace strategy=optional-mass patterns=0 in=1 out=0 us=[0-9]+ "
                                rb"descriptor_bytes=([0-9]+) outcome=budget")


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object)


def scalar(body):
    """Require one full, canonical, nonnegative xsd:integer binding."""
    try:
        data = json.loads(body, object_pairs_hook=unique_object)
        lexical = data["results"]["bindings"][0]["n"]["value"]
        if re.fullmatch(r"0|[1-9][0-9]{0,19}", lexical):
            number = int(lexical)
            if number <= MAX_COUNT and data == expected_document(number):
                return number
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError):
        pass
    return None


def memory(folder, shutdown):
    file = folder / "budget-1"
    entries = file.read_bytes().splitlines() if file.exists() else []
    if not entries:
        require(shutdown != "complete")
        return None
    item, = entries
    record = json.loads(item, object_pairs_hook=unique_object)
    validate(record, 1, LIMITS["memory_mb"])
    return record


def observed(samples):
    complete = [sample for sample in samples if sample is not None]
    require(all(isinstance(pair, list) and len(pair) == 2 and all(uint(x) for x in pair) for pair in complete))
    data = dict(readings=len(complete), unavailable=len(samples) - len(complete))
    if not complete:
        return data
    for index, key in enumerate(("rss", "footprint")):
        high = max(pair[index] for pair in complete)
        data[key] = high
        if samples[0]:
            data[f"before_{key}"] = samples[0][index]
            data[f"growth_{key}"] = high - samples[0][index]
        if len(samples) > 1 and samples[-1]:
            data[f"after_{key}"] = samples[-1][index]
    return data


def replay_plan(folder, row, mode, job, project=projection):
    mass, policy = mode.split("/")
    planned = policy != "scalar"
    raw = (folder / "trace").read_bytes()
    decisions = (folder / "decisions").read_bytes()
    events, choices = telemetry(raw, decisions)
    refusal = [match for line in raw.splitlines() if (match := DESCRIPTOR_REFUSAL.fullmatch(line))]
    if refusal:
        denied, = refusal
        require(not choices and int(denied[1]) > 0)
        require(row["memory"] is None or row["memory"]["refusals"] > 0)
        row.update(selection="descriptor_refused", physical=project(events))
        return
    plan = inspect(raw, mass, planned, decisions)
    if plan is None:
        # A timeout can occur before the reader returns to the planner.
        row.update(selection="unconfirmed", physical=project(events),
                   provisional=Counter(choice["outcome"] for choice in choices))
        return
    log = plan["logical"]
    fields = set(WORK)
    if mass == "defer":
        fields.update(EXTRA_FIELDS["follow"], DEFER_FIELDS)
    else:
        fields.update(EXTRA_FIELDS[mass])
    if planned:
        fields.update(ROOT_FIELDS)
        if mass == "direct":
            fields.update(LIVE_FIELDS)
    require(set(log) == fields and all(uint(n) for n in log.values()))
    require(log["exceptions"] <= log["components"] <= 16)
    require(log["corrections"] <= log["repeated"] <= log["seeks"] + log.get("point_hits", 0))
    if row["memory"] is not None:
        require(log["descriptor_bytes"] + log.get("heads_bytes", 0) <= row["memory"]["peak_reserved_bytes"])
    if log.get("heads_refused"):
        require(log["heads_refused"] == 1 and log["heads_bytes"] == 0 and not choices)
        require(row["memory"] is None or row["memory"]["refusals"] > 0)
        row.update(selection="heads_refused", physical=project(events), fallback=log)
        return
    require(log.get("joined", 0) <= 1 and log.get("races", 0) == 0)
    width = job.width if log.get("joined") else 0
    live = log.get("live", 0)
    status = selection(log, choices, policy, width, live)
    if choices:
        low, high = choices[0]["inputs"]
        # The two extremes are known. Any intervening list is bounded by them.
        bounds = (low * (width - 1) + high, low + high * (width - 1))
        row.update(decision=choices[0]["reason"], minimum=low)
    else:
        bounds = None
    physical = project(events, status, width, live, bounds)
    if status == "accepted":
        require(log["base_probes"] == width)
    row.update(logical=log, selection="direct" if mode == "direct/scalar" else status, physical=physical)


def replay(folder, packet, mode, job, *, route=None, project=projection):
    require(packet["query"] == digest(job.query) and packet["mode"] == mode)
    reply = packet["reply"]
    status = reply["status"]
    if status in ("window", "space"):
        require(not folder.exists() and set(packet) == {"query", "mode", "reply"})
        return dict(status=status)
    require(status in PIPE_STATUSES | ABORTS)
    shutdown = packet["shutdown"]
    require(shutdown in ("complete", "aborted", "failed"))
    require(reply.get("aborted", False) == (shutdown == "aborted"))
    row = dict(status=status, shutdown=shutdown, memory=memory(folder, shutdown),
               process=observed(packet["samples"]))
    require((packet["body"] is not None) == (status == "ok"))
    if status == "ok":
        number = scalar(bytes.fromhex(packet["body"]))
        if number is None or reply["id_rows"] != 1:
            row.update(status="invalid_scalar")
        else:
            row.update(number=number)
            if job.expected is not None and number != job.expected:
                row.update(status="mismatch")
    replay_plan(folder, row, route or mode, job, project)
    return row


def confirmed(row):
    return row["status"] == "ok" and row["shutdown"] == "complete" and "logical" in row


def cross_source(scalar, candidate):
    """The consumer must see the same ascending sequence. Keep unpriced storage separate."""
    a, b = scalar["logical"], candidate["logical"]
    if candidate["selection"] != "accepted":
        require(a == {k: n for k, n in b.items() if k not in ROOT_FIELDS})
    else:
        require(all(a[key] == b[key] for key in a if key not in {"counts", "seeks", "base_probes"}))
        require(probes(a) - a["base_probes"] == probes(b) - b["base_probes"])
        # The scalar source seeks each smallest-list key, plus a terminal
        # seek unless that list ended at the largest representable ID.
        extra = a["seeks"] - b["seeks"]
        require(extra in (candidate["minimum"], candidate["minimum"] + 1))
        require(a["counts"] >= b["counts"])


def cross_order(ordered, point):
    a, b = ordered["logical"], point["logical"]
    if ordered["selection"] != point["selection"]:
        return "source_changed"
    hits, misses = coupled(a, b)
    require(b["point_reads"] + misses <= b["sources"] * b["live"])
    require(hits + misses <= b["counts"] and b["credits"] == 0)
    require(2 * (probes(b) - b["base_probes"]) <= 3 * (probes(a) - a["base_probes"]))
    return "checked"
