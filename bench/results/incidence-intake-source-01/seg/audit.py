"""Replay Mac construction clocks, resources and byte-equivalence evidence."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from proof import (BASE, DEADLINE, MINIMUM, VERSION, artifacts, c, check_logs, digest, encode,
                   evidence, inventory, manifest, need, parse, programs, small)
from meter import COLUMNS, HEADER, KINDS, ROLES, thresholds


def table(data, mode, phase, duration):
    lines = data.decode("ascii").splitlines(keepends=True)
    need(len(lines) >= 3 and lines[0] == HEADER, "trace header or coverage")
    allowed = ({"dictionary"} if phase == "map" else
               {"producer","writer"} | ({"importer"} if mode == "pipe" else set()))
    high = {}
    positive = dict.fromkeys(ROLES, 0)
    clock = maxgap = 0
    minimum = 1 << 64
    for line in lines[1:]:
        row = dict(zip(COLUMNS, map(int, line.split()), strict=True))
        need(line == "\t".join(map(str,row.values()))+"\n" and min(row.values()) >= 0, "trace encoding")
        thresholds(row, mode)
        end = row.pop("elapsed_ns")
        need(clock < end <= duration, "trace order")
        maxgap = max(maxgap, end-clock)
        clock = end
        minimum = min(minimum, row.pop("free_B"))
        for role in ROLES:
            if row[role + "_rss_B"]:
                need(role in allowed, "unexpected live role")
                positive[role] += 1
        need(row["rss_sum_B"] == sum(row[r + "_rss_B"] for r in ROLES), "RSS sum")
        for f in ("logical_B", "allocated_B"):
            need(row[f] == sum(row[k + "_" + f] for k in KINDS), "disk sum")
            row["scratch_" + f] = row["codes_" + f] + row["other_" + f]
            row["transient_" + f] = row["scratch_" + f] + row["staged_" + f]
        for k,v in row.items():
            high[k] = max(high.get(k,0), v)
    need(all(positive[k] for k in allowed), "missing role sample")
    need(row["rss_sum_B"] == row["other_logical_B"] == row["staged_logical_B"] == 0
         and row["image_logical_B"] == (c.SEG if phase == "build" else 0)
         and row["dictionary_logical_B"] == c.DICT and row["metadata_logical_B"] == 692
         and row["codes_logical_B"] == (c.CODES if mode == "file" else 0), "terminal snapshot")
    return dict(samples=len(lines)-1, positive=positive, min_free_B=minimum,
                maximum_gap_ns=max(maxgap,duration-clock), peaks=high)


def analyze(record):
    ref = evidence()
    plan = parse(small(record / "plan.json"))
    mode = plan["mode"]
    need(mode in ("file", "pipe") and plan["version"] == VERSION and plan["reference"] == BASE
         and plan["kit"] == digest(small(HERE / "SHA256SUMS")) and plan["platform"] == "darwin"
         and plan["minimum_free_B"] == MINIMUM <= plan["initial_free_B"]
         and plan["hdt_sha256"] == c.source["hdt_sha256"] and plan["rows"] == c.N, "setup")
    tools = programs(small(record / "programs.txt"), plan["binary_manifest"])
    need(tools == plan["programs"], "program pins")
    wall = parse(small(record / "construction.json"))["wall_ns"]
    need(type(wall) is int and 0 < wall <= DEADLINE, "construction clock")
    payload = check_logs(record, mode)
    phases = {}
    endpoint = 0
    for label in (["map","build"] if mode == "file" else ["build"]):
        item = parse(small(record / (label + ".json")))
        start, duration = item["begin_ns"], item["elapsed_ns"]
        need(item["complete"] is True and type(start) is type(duration) is int
             and endpoint <= start < start + duration <= wall, "phase window")
        endpoint = start + duration
        need(set(item["usage"]) == ({"dictionary"} if label == "map" else {"producer","writer"}), "roles")
        for info in item["usage"].values():
            need(type(info["exit"]) is int and info["exit"] == 0 and
                 0 < info["done_ns"] <= duration and info["rss_B"] > 0 and
                 min(info["user_s"],info["sys_s"]) >= 0, "process exit")
        trace = table(small(record / (label + ".tsv"), 32 << 20), mode, label, duration)
        phases[label] = {**item, **trace}
    maxima = {k:max(t["peaks"][k] for t in phases.values()) for k in phases["build"]["peaks"]}
    return dict(mode=mode, rows=c.N, wall_ns=wall, rows_per_s=c.N*10**9/wall,
                payload=payload, phases=phases, sampled_max_B=maxima,
                stream_proof="identical SEG bytes under historical reader",
                importer_exit="inferred zero from producer admission" if mode == "pipe" else "wait4",
                historical=ref, same_rect=tools["rect"] == ref["programs"]["rect"],
                historical_time_over_current=ref["wall_ns"]/wall,
                historical_peak_minus_current_logical_B=ref["sampled_max_B"][1]-maxima["logical_B"])


def verify_record(record, pin):
    files = manifest(small(record / "SEAL"), pin)
    inventory(record, set(files) | {"SEAL"})
    for key, h in files.items():
        need("/" not in key and digest(small(record / key, 32 << 20)) == h, "record seal")
    if "failure.json" in files:
        need("summary.json" not in files or "construction.json" in files, "failure record")
        return {"failed":parse(small(record / "failure.json")), "files":len(files)}
    result = analyze(record)
    expected = {"plan.json","programs.txt","codes.json","writer.stdout","writer.stderr",
                "producer.stderr","build.json","build.tsv","construction.json","summary.json"}
    if result["mode"] == "file":
        expected.update(("map.json","map.tsv","dictionary.stdout","dictionary.stderr"))
    need(set(files) == expected and encode(result) == small(record / "summary.json"), "summary replay")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("record", type=Path)
    parser.add_argument("seal")
    parser.add_argument("--ready", type=Path, help="optional full artifact rehash")
    args = parser.parse_args()
    result = verify_record(args.record, args.seal)
    if "failed" in result:
        print(encode(result).decode(), end="")
        raise SystemExit(1)
    if args.ready:
        need(artifacts(args.ready, args.record, result["mode"], True) == result["payload"], "outputs")
    print(encode(result).decode(), end="")
