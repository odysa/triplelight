"""Recheck the full stream receipts without needing any snapshot page."""

import json
import re

import field
from scale_policy import read, require


def unique(entries):
    data = dict(entries)
    require(len(data) == len(entries), "duplicate field")
    return data


def integer(value):
    return type(value) is int and value >= 0


def reader(data, order, n, digest=None):
    require(
        data.get("schema") == "native-feed-v1"
        and data["order"] == order
        and data["encoding"] == "u64le[3]"
        and integer(data["rows"])
        and data["rows"] == n
        and integer(data["sample"])
        and data["sample"] == 0
        and data["sample_sha256"] is None
        and re.fullmatch(r"[a-f0-9]{64}", data["sha256"]),
        "bad native receipt",
    )
    if digest is not None:
        require(data["sha256"] == digest, "source digest drift")
    return data["sha256"]


def answers(path, arm):
    """Validate counts, request order, work fields and ordered digests."""
    expected = [(o, i, k) for o in range(6) for i in range(4) for k in field.KINDS]
    data = {}
    for line in path.read_text().splitlines():
        row = json.loads(line, object_pairs_hook=unique)
        key = row["order"], row["sample"], row["kind"]
        require(all(integer(x) for x in key[:2]), "request index")
        count = row["rows"]
        require(
            integer(count) and integer(row["hash"]) and row["hash"] < 2**64,
            "integer probe result",
        )
        require(
            count > 0 if key[2] == "pair" else count == int(key[2] != "miss"),
            "unexpected probe length",
        )
        require(key not in data, "repeated probe")
        if arm != "truth":
            require(integer(row["ns"]), "probe time")
        if arm == "E":
            require(
                all(integer(v) for k, v in row.items() if k != "kind")
                and row["bytes"] == row["directory"] + row["images"]
                and row["seeks"] >= row["leaves"],
                "probe work",
            )
        data[key] = count, row["hash"]
    require(list(data) == expected, "wrong or missing requests")
    return data


def counters(loc, arm):
    if arm == "F":
        result = field.parse_text(loc)
    else:
        result = json.loads((loc / "stdout").read_bytes(), object_pairs_hook=unique)
    require(
        all(integer(v) for k, v in result.items() if k != "mode"), "negative counters"
    )
    return result


def build(loc, arm, n, signature):
    result = counters(loc, arm)
    require(
        result["rows"] == n
        and signature["bytes"]
        == result["bytes"]
        == sum(result[k] for k in ("payload", "navigation", "replicas", "framing"))
        and result["bytes"] > 0,
        "bad construction accounting",
    )
    if arm == "E":
        require(
            result["mode"] == "build" and result["width"] == 256 and result["ns"] > 0,
            "tile settings",
        )
    else:
        require(
            result["source"] == result["pos_source"] == n
            and result["spill"] == 0
            and result["build_ns"] > 0
            and result["write_ns"] > 0,
            "dual stream construction",
        )
    return result


def reconstruction(loc, arm, order, n, signature):
    result = counters(loc, arm)
    if arm == "E":
        require(
            result["mode"] == order
            and result["width"] == 256
            and result["rows"] == n
            and result["bytes"] == signature["bytes"]
            and result["directory"] + result["images"]
            == result["bytes"] + result["repeated_bytes"]
            and result["decoded"] >= n
            and result["ns"] > 0,
            "ordered grid reconstruction",
        )
    else:
        require(
            order == "spo"
            and result["verified"] == result["walk"] == result["complete"] == 1
            and result["distinct"] == result["rows"] == n
            and result["input_bytes"] == signature["bytes"],
            "grammar reconstruction",
        )
    return result


def cache_start(data, names, state, sizes, page):
    require(
        data["verified"] is True and data["state"] == state, "page cache unverified"
    )
    require([x["file"] for x in data["pages"]] == list(names), "cache input list")
    for item in data["pages"]:
        pages = (sizes[item["file"]] + page - 1) // page
        require(
            item["pages"] == pages
            and item["resident"] == (0 if state == "cold" else pages),
            "cache inventory",
        )


def completed(folder, orders, rows, expected):
    usage = read(folder / "resources.json")
    require(
        usage["status"] == "ok" and usage["wall_ns"] > 0, "phase " + usage["status"]
    )
    if not orders:
        require(usage["exit_code"] == 0, "probe failed")
        return {}
    procs = usage["processes"]
    require(
        set(procs) == {"worker", *orders}
        and all(q["exit_code"] == 0 for q in procs.values()),
        "incomplete pipeline",
    )
    peaks = [q["max_rss_bytes"] for q in procs.values()]
    require(
        usage["rss_largest_process"] == max(peaks)
        and usage["rss_sum_of_maxima"] == sum(peaks),
        "resource summary",
    )
    return {
        order: reader(
            json.loads(
                (folder / (order + ".log")).read_bytes(), object_pairs_hook=unique
            ),
            order,
            rows,
            expected.get(order),
        )
        for order in orders
    }
