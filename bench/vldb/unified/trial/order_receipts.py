"""Portable verifier for paired constructions and ordered, strict-EOF streams."""

import json
import re

import field
import flow_checks as check
import matrix
import order_policy as plan
import scale_audit
import scale_feed
from resources import identity
from scale_policy import require

SECTIONS = ("payload", "navigation", "replicas", "framing")
WORK = ("open_ns", "scan_ns", "read_bytes", "decoded", "sorted", "buffered")


def strict(path):
    return json.loads(path.read_bytes(), object_pairs_hook=check.unique)


def image(sig):
    require(
        set(sig) == {"bytes", "sha256"}
        and check.integer(sig["bytes"])
        and sig["bytes"] > 0
        and re.fullmatch("[0-9a-f]{64}", sig["sha256"]),
        "invalid image signature",
    )
    return sig


def sorted_feed(path, order, n):
    item = strict(path)
    require(
        item["order"] == order
        and item["rows"] == n
        and item["bytes"] == 24 * n
        and item["capacity"] >= n
        and all(
            check.integer(item[k])
            for k in ("rows", "bytes", "capacity", "load_sort_ns", "emit_ns")
        ),
        "wrong sort receipt",
    )
    return item


def construction(folder, phase):
    sig = image(strict(folder / "image.json"))
    header = strict(folder / "stdout")
    if phase.streamed:
        cost = header["array_bytes"]
        n = phase.rows
        require(
            header["action"] == "build"
            and header["distinct"]
            == header["spo_records"]
            == header["pos_records"]
            == n
            and header["grant"] == plan.GRANT
            and len(cost) == 3
            and all(check.integer(v) and 0 < v <= header["grant"] for v in cost)
            and re.fullmatch("[0-9a-f]{16}", header["stamp"])
            and 0 < header["groups"] <= n
            and type(header["projected"]) is bool
            and len(header["alphabet"]) == 3
            and all(check.integer(v) and 0 < v <= n for v in header["alphabet"]),
            "wrong stream construction",
        )
        parts = header
    else:
        require(
            header["engine"] == "succinct"
            and header["format"] == "unified-build-v1"
            and header["input_rows"] == phase.rows
            and all(
                check.integer(header[k]) for k in ("load_ns", "build_ns", "persist_ns")
            ),
            "wrong batch construction",
        )
        parts = header["size"]
    require(
        all(check.integer(parts[k]) for k in SECTIONS)
        and parts["replicas"] == 0
        and sig["bytes"] == parts["total"] == sum(parts[k] for k in SECTIONS),
        "wrong physical accounting",
    )
    return dict(
        image=sig,
        sections={k: parts[k] for k in SECTIONS},
        header=header,
        index_bytes_per_triple=sig["bytes"] / phase.rows,
    )


def pipe(folder, phase, feeds, use):
    orders = phase.orders
    if not orders or phase.full:
        check.completed(folder, orders, phase.rows, feeds)
        return
    procs = use["processes"]
    peaks = [v["max_rss_bytes"] for v in procs.values()]
    require(
        set(procs) == {"worker", *orders}
        and all(v["exit_code"] == 0 for v in procs.values())
        and use["rss_largest_process"] == max(peaks)
        and use["rss_sum_of_maxima"] == sum(peaks),
        "sort pipe failed",
    )
    sorted_feed(folder / (orders[0] + ".log"), orders[0], phase.rows)


def measured(folder, phase, sizes, feeds):
    admission = strict(folder / "admission.json")
    require(
        admission["extra"] == phase.space
        and admission["reserve"] == plan.RESERVE
        and admission["free"] >= phase.space + plan.RESERVE,
        "wrong disk admission",
    )
    state = strict(folder / "cache.json")
    if phase.state != "unknown":
        check.cache_start(state, phase.inputs(), phase.state, sizes, 4096)
    else:
        require(state["state"] == "unknown", "wrong proof state")
    use = strict(folder / "resources.json")
    require(use["status"] == "ok" and use["wall_ns"] > 0, "incomplete process")
    pipe(folder, phase, feeds, use)
    if phase.orders:
        require(use["free_low_bytes"] >= plan.RESERVE, "disk reserve crossed")
    return use


def ordered(folder, phase, sig):
    fields = field.parse_text(folder)
    require(
        fields["verified"] == 1
        and fields["bytes"] == sig["bytes"]
        and fields["rows"] == phase.rows
        and fields["grant"] == plan.GRANT
        and fields["order"] == plan.ORDERS.index(phase.action)
        and all(check.integer(fields[k]) for k in WORK),
        "incomplete ordered replay",
    )
    return fields


def queries(folder, phase, use, build, gold):
    path = folder / "stdout"
    with path.open("rb") as stream:
        header = json.loads(next(stream), object_pairs_hook=check.unique)
        require(
            header["engine"] == "succinct"
            and header["proof"] is (phase.action == "proof")
            and header["size"]
            == dict(build["sections"], total=build["image"]["bytes"]),
            "wrong operation worker or image",
        )
        for row in stream:
            item = json.loads(row, object_pairs_hook=check.unique)
            require(
                all(check.integer(item[k]) for k in ("slot", "rows", "fold")),
                "noninteger answer",
            )
    stage = dict(use, header=header, action=phase.action)
    return scale_audit.answer_output(path, stage, gold)


def assess(folder, phase, sizes, feeds, earlier, gold):
    use = measured(folder, phase, sizes, feeds)
    action = phase.action
    result = dict(use=use)
    if action == "sort":
        result["sort"] = sorted_feed(folder / "stderr", "pos", phase.rows)
        sig = image(strict(folder / "file.json"))
        require(sig["bytes"] == phase.rows * 24, "sort length")
        result["file"] = sig
    elif action == "build":
        result.update(construction(folder, phase))
        sort = earlier.get(phase.arm + "-sort")
        if phase.streamed and not phase.full:
            require(sort is not None, "no preceding sort")
        sort_time = sort["use"]["wall_ns"] if sort else 0
        result["wall_tps"] = phase.rows * 1e9 / use["wall_ns"]
        result["including_sort_tps"] = phase.rows * 1e9 / (use["wall_ns"] + sort_time)
        result["temporary_pos"] = sort["file"]["bytes"] if sort else 0
    else:
        build = earlier[phase.arm + "-build"]
        sig = build["image"]
        if action == "verify":
            require(
                strict(folder / "stdout")
                == dict(
                    action=action,
                    distinct=phase.rows,
                    total=sig["bytes"],
                    grant=plan.GRANT,
                ),
                "wrong reopened relation",
            )
        elif action in plan.ORDERS:
            result["scan"] = ordered(folder, phase, sig)
        else:
            result["answer"] = queries(folder, phase, use, build, gold)
    return result


def source(root, part):
    if part == "native":
        return None, {}
    packet = root / "packet"
    dump = strict(root / "binding.json")["dump"]
    _, gold, pins = matrix.packet(packet, dump)
    require(
        len(gold) == 697 and pins == strict(root / "binding.json")["packet"],
        "changed oracle",
    )
    require(
        identity(packet / "manifest.json") == strict(root / "binding.json")["manifest"],
        "changed trace",
    )
    return gold, {"rows.bin": dump["bytes"]}


def provenance(binding):
    store = binding["store"]
    require(scale_feed.store_info(store["files"]) == store, "wrong snapshot")
    require(
        set(binding["feeds"]) == set(binding["census"]) == {"spo", "pos"}, "source pair"
    )
    for order, expected in binding["feeds"].items():
        receipt = binding["census"][order]
        raw = receipt["feed"]
        if order == "spo":
            require(raw["sample"] == plan.SAMPLE, "changed sample count")
            if binding["part"] == "projection":
                require(
                    binding["dump"]
                    == dict(bytes=plan.SAMPLE * 24, sha256=raw["sample_sha256"]),
                    "unbound projection",
                )
            raw = dict(raw, sample=0, sample_sha256=None)
        check.reader(raw, order, plan.SOURCE_ROWS, expected)
        fields = receipt["census"]
        require(
            fields["rows"] == fields["source"] == plan.SOURCE_ROWS
            and receipt["process"]["status"] == "ok"
            and receipt["process"]["exit_code"] == 0,
            "source failed",
        )
        if order == "spo":
            require(
                fields["cap"] == 65536 and fields["subjects"] == plan.SUBJECTS,
                "wrong subject count",
            )
        else:
            require(fields["predicates"] == plan.PREDICATES, "wrong predicate count")


def replay(root, part, protocol):
    binding = strict(root / "binding.json")
    require(
        binding["part"] == part
        and binding["boot"] == protocol["boot"]
        and binding["protocol"] == protocol
        and protocol["design"] == plan.design(),
        "wrong design or boot",
    )
    provenance(binding)
    gold, sizes = source(root, part)
    sizes.update({k: v["bytes"] for k, v in binding["store"]["files"].items()})
    rows, failures, images, sorts = {}, {}, {}, {}
    for phase in plan.schedule(part):
        folder = root / phase.name
        verdict = strict(folder / "verdict.json")
        require(
            verdict["spec"] == phase.spec() and verdict["boot"] == protocol["boot"],
            "phase drift",
        )
        if verdict["status"] != "ok":
            failures[phase.name] = verdict["status"]
            continue
        if phase.arm in images:
            sizes["image"] = images[phase.arm]["bytes"]
        if phase.arm in sorts:
            sizes["pos.bin"] = sorts[phase.arm]["bytes"]
        row = assess(folder, phase, sizes, binding["feeds"], rows, gold)
        if phase.action == "build":
            images[phase.arm] = row["image"]
        if phase.action == "sort":
            sorts[phase.arm] = row["file"]
        rows[phase.name] = row
    identical = all(
        len(set(v["sha256"] for v in data.values())) <= 1 for data in (images, sorts)
    )
    return dict(
        part=part,
        successes=rows,
        failures=failures,
        agreeing_files=identical,
        complete=not failures and identical,
    )
