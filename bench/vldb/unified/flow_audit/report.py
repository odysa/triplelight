"""Replay all starts, keep both admission failures and compare eligible slots."""

from . import answers, paired, stages
from .capture import PINS, authenticated, data, unpack, validate, require


def analysis(files, raw):
    protocol, report, base = validate(files, raw)
    plan = protocol["design"]
    status = data(raw["result/status.json"])
    order = [p["name"] for p in plan["launches"]]
    require(len(order) == len(set(order)) == 14, "scheduled launches")
    require(set(status) == set(report["attempts"]) == set(order), "coverage")
    sizes = {k: v["bytes"] for k, v in base["files"].items()}
    starts = {}
    batches = {}
    work = {}
    gold = answers.reference(raw)
    for phase in plan["launches"]:
        name = phase["name"]
        arm = phase["arm"]
        expected = report["attempts"][name]
        size = report["images"][arm]["bytes"] if arm in report["images"] else 0
        item = stages.admission(
            phase, raw, {**sizes, "image": size}, protocol["page"], expected
        )
        require(item["status"] == status[name], "launch status")
        starts[name] = item
        if item["status"] != "ok":
            continue
        usage = stages.metrics(phase, raw, plan, expected, report["feeds"])
        folder = f"result/{name}/"
        stdout = raw[folder + "stdout"]
        if phase["action"] == "probe":
            batch = answers.parse(stdout, arm)
            clocks = answers.verify(
                batch, arm, gold, raw[folder + "stderr"], expected, work
            )
            item.update(clocks)
            item.update(
                {k: usage[k] for k in ("user_s", "system_s", "in_blocks", "out_blocks")}
            )
            batches[name] = batch
        else:
            item.update(usage)
            item["cpu_s"] = expected["cpu_s"]
            item["input_rows_per_s"] = round(expected["native_input_rows_per_s"])
            if phase["action"] != "truth":
                item["worker"] = stages.counters(phase, stdout, base["rows"], size)
                if phase["action"] == "build":
                    item["migration_rows_per_s"] = round(
                        base["rows"] * 1e9 / usage["wall_ns"]
                    )
                    require(
                        item["migration_rows_per_s"]
                        == round(expected["migration_rows_per_s"]),
                        "build rate",
                    )
    return dict(
        schema="full-relation-secondary-v1",
        pins=PINS,
        order=order,
        probe_slots_scheduled=120 * 8,
        probe_slots_verified=sum(map(len, batches.values())),
        rows_per_start=sum(rows for rows, _ in gold),
        reference_pair_rows=[
            rows for k, (rows, _) in zip(answers.SEQUENCE, gold) if k[2] == "pair"
        ],
        space=stages.storage(report, base),
        phases=starts,
        paired=paired.analyze(batches, starts),
    )


def replay(folder):
    files = authenticated(folder)
    return analysis(files, unpack(files))
