"""Independent packed-pool credit replay for the serial OPTIONAL diagnostic."""
from collections import defaultdict
import re


REQUEST = 1 << 20


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def records(lines):
    events = defaultdict(list)
    for line in lines:
        require(re.fullmatch(r"[a-z_]+(?: [a-z0-9_]+=[a-z0-9_-]+)+", line), "malformed event")
        label, *tokens = line.split()
        fields = {}
        for token in tokens:
            key, value = token.split("=")
            require(key not in fields, "duplicate field")
            fields[key] = int(value) if value.isdecimal() else value
        events[label].append(fields)
    return events


def one(events, label):
    rows = events[label]
    require(len(rows) <= 1, "multiple " + label)
    return rows[0] if rows else None


def posting_work(events):
    work = events["packed_workspace"]
    tail = events["packed_tail"]
    access = events["packed_access"]
    built = [row for row in work if row["state"] == "admitted"]
    require(len(tail) == len(built) == len(work) <= len(access)
            and all(t["action"] == "build" for t in tail),
            "unexpected warm hit or incomplete posting")
    retained = scratch = 0
    for posting, grant, frame in zip(tail, built, access[:len(tail)], strict=True):
        require(posting["bytes"] == grant["retained"] >= 168
                and posting["rows"] == frame["matched_rows"], "posting charge")
        retained += grant["retained"]
        scratch += grant["scratch"]
    return retained, scratch


def charge(events, policy, variant, admitted, active, sizes):
    role = one(events, "packed_roles")
    scratch = one(events, "packed_scratch")
    split = one(events, "packed_split")
    source = one(events, "packed_source")
    access = events["packed_access"]
    multi = one(events, "packed_multi")
    pair = one(events, "packed_filter")
    standard = one(events, "packed_intersection")
    require(sum(x is not None for x in (multi, pair, standard)) == int(admitted),
            "completed kernel disagrees with response")
    physical = dict(payload=0, frames=0, decoded=0, masks=0)
    for row in access:
        require(row["frame_rows"] == row["decoded_rows"] + row["mask_rows"]
                and row["matched_rows"] <= row["frame_rows"] <= row["frames"] * 256
                and 0 < row["payload_bytes"] <= 6171 * row["frames"]
                and all(not row[k] for k in ("references", "lane_rows", "gap_frames", "shared_frames",
                                             "donor_retries", "donor_bytes", "donor_rows",
                                             "donor_decoded_rows")), "unexpected V5 frame")
        physical["payload"] += row["payload_bytes"]
        physical["frames"] += row["frames"]
        physical["decoded"] += row["decoded_rows"]
        physical["masks"] += row["mask_rows"]
    if pair or multi:
        kernel = pair or multi
        require(len(sizes) == (2 if pair else 3) and kernel["input_rows"] == min(sizes),
                "source arity or cardinality")
        route = pair["mode"] if pair else multi["policy"]
    else:
        route = "postings" if standard else "decline"
    require(bool(access) == admitted and bool(pair or multi) == (route in ("target", "fence", "window", "adaptive")),
            "unexpected kernel or access")
    if standard:
        require(standard["inputs"] == len(access) == len(sizes)
                and standard["rows"] == active["callbacks"]
                and sorted(sizes) == sorted(a["matched_rows"] for a in access), "posting shape")
    retained, build = posting_work(events)
    extra = 0
    require(bool(source) == (route == "target"), "dense source missing or unexpected")
    if source:
        require(policy == "hybrid" and source["state"] == "admitted" and len(access) == 2
                and access[-1]["matched_rows"] == min(sizes), "target input")
        extra = access[-1]["payload_bytes"] + (12 << 10)
        require(extra == source["scratch"], "dense source debit")
    require(bool(role) == (bool(scratch) and variant in ("roles", "both")), "wrong sizing")
    require(not split or variant in ("split", "both"), "unrequested split")
    asked = parts = rollback = 0
    if scratch:
        require(policy != "full", "filter under posting control")
        asked = scratch["requested"]
        if role:
            # Four-order V5, 64-bit process. No donor, rank coverage
            # or fetch planner. Every eligible source spans ≤64 frames.
            require(role["targets"] == (328 << 10) and asked == role["source"] + role["targets"],
                    "target working set")
            if access:
                # At most 512 source IDs cannot cross the 768-word
                # flush threshold. The source is therefore logged
                # before any target, including early-empty batches.
                require(access[0]["matched_rows"] == min(sizes) <= 512
                        and role["source"] == access[0]["payload_bytes"] + (12 << 10),
                        "source span disagrees with encoded payload")
        else:
            require(asked == REQUEST, "fixed control changed")
        require(scratch["source"] in ("local", "split", "declined"), "unexpected lender")
        if split:
            parts, rollback, extra = split["parts"], split["rollback"], split["charged"]
        else:
            extra = asked if scratch["source"] == "local" else 0
        require((scratch["source"] != "declined") == bool(pair or multi), "scratch dispatch")
    require(active["charged"] == retained + build + extra, "gross request mismatch")
    expected = retained + extra - rollback if not standard else retained
    if active["callbacks"]:
        require(active["callback_peak"] == expected
                and active["callback_sum"] == active["callbacks"] * expected,
                "per-callback credit identity")
    return dict(route=route, scratch=asked, split=parts, rollback=rollback,
                local=int(bool(scratch and scratch["source"] == "local")),
                target_input=extra if source else 0, **physical)
