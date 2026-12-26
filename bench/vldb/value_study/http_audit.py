#!/usr/bin/env python3
"""Check one paired HTTP schedule and report every programmed call."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re

import http_virtuoso
from audit import check_sample, latency, positive, read, require, signature
from http_fuseki import JARS
from http_oxigraph import VERSION as OX_VERSION
from inputs import ARMS, POLICY, texts
from prep import MANIFEST, expected_answers


def check_plan(plan):
    suite = plan["suite"]
    queries = texts(suite)
    spec = MANIFEST["fixtures"][suite]
    arm, peer = plan["arms"]
    require(plan["protocol"] == "http-peer-1" and arm in ARMS and peer in {"fuseki", "oxigraph", "virtuoso"}, "protocol")
    release, tool = plan["release"], plan[peer]
    require(signature(plan["host"]["boot"]) and signature(release["commit"], 40)
            and signature(release["server"]), "host or binary identity")
    require(release["settings"] == list(ARMS[arm]) and release["policy"] == POLICY.get(arm), "settings")
    if peer == "virtuoso":
        server_build = re.fullmatch(r"7[.]2[.]17[.](\d+)(?:-pthreads)?", tool["release"])
        require(tool["version"] == http_virtuoso.VERSION and server_build
                and tool["client"] == "07.20." + server_build[1]
                and signature(tool["binary_sha256"]) and signature(tool["client_sha256"])
                and tool["threads"] == plan["threads"] and tool["profile"] == http_virtuoso.PROFILE,
                "Virtuoso identity")
    elif peer == "oxigraph":
        require(tool["version"] == OX_VERSION and signature(tool["binary_sha256"])
                and tool["loader"] == "load" and tool["optimization"] == "optimize"
                and tool["server"] == "serve-read-only", "Oxigraph identity")
    else:
        require(tool["version"] == "5.4.0" and tool["java"] and tool["jars_sha256"] == JARS
                and tool["jar_count"] == 86 and tool["loader"] == "phased", "Fuseki identity")
        require(positive(tool["heap_mib"]) and tool["flags"] == [
            f"-XX:ActiveProcessorCount={plan['threads']}", f"-Xmx{tool['heap_mib']}m"], "Java controls")
    require(plan["timeout_s"] == 180 and plan["cache_mib"] == 6144 and plan["warm"] % 2 == 0
            and all(positive(plan[k]) for k in ("trials", "warm", "threads", "batch_timeout_s", "build_mib")),
            "budgets")
    require(all(plan[k] == spec[k] for k in ("source", "source_bytes", "lines", "distinct")), "fixture")
    require(plan["order"] == list(queries) and set(plan["references"]) == set(queries), "requests")
    for row in expected_answers(suite, queries):
        key = row["key"]
        ref = plan["references"][key]
        require(ref["status"] == "ok" and ref["query"] == row["query_sha256"] and signature(ref["wire"])
                and ref["ordered"] == ("ORDER BY" in queries[key].upper())
                and ref["typed"] == [int(row["rows"]), row["typed_sha256"]], "reference")


def check_oxigraph_build(build):
    stages = build["stages"]
    loaded = stages["load"]["status"] == "ok"
    require(set(stages) == ({"load", "optimize"} if loaded else {"load"}), "Oxigraph stages")
    for stage in stages.values():
        require(stage["status"] in {"ok", "error", "timeout", "oom"} and positive(stage["ns"])
                and (stage["status"] != "ok" or stage["rc"] == 0), "Oxigraph subprocess")
    last = stages["optimize"] if loaded else stages["load"]
    require(build["ns"] == sum(s["ns"] for s in stages.values())
            and build["peak_rss"] == max(s["peak_rss"] for s in stages.values())
            and build["rc"] == last["rc"], "Oxigraph build accounting")
    if last["status"] == "ok":
        require(build["status"] == ("ok" if signature(build.get("manifest")) else "format_error"), "RocksDB image")
    else:
        require(build["status"] == last["status"], "Oxigraph build failure")


def check_start(record, plan):
    build = record["build"]
    launched = build["status"] == "ok"
    require(build["status"] in {"ok", "error", "format_error", "timeout", "oom"}
            and positive(build["ns"]), "build state")
    if record["arm"] == "oxigraph":
        check_oxigraph_build(build)
    if record["arm"] == "virtuoso" and launched:
        profile = plan["virtuoso"]["profile"]
        require(build["graph"] == profile["graph"].format(suite=plan["suite"])
                and build["triples"] == plan["distinct"] and build["select_only"] is True
                and build["staged_bytes"] == plan["source_bytes"] and 0 < build["staging_ns"] <= build["ns"]
                and 0 < build["loader_rss"] <= build["peak_rss"], "Virtuoso graph or loader evidence")
    if launched:
        require(build["rc"] == 0 and positive(build["bytes"]) and positive(build["peak_rss"]), "build evidence")
        if record["arm"] == plan["arms"][0]:
            require(signature(build["manifest"]) and sum(build["files"].values()) == build["bytes"], "image")
            verify = record["verify"]
            launched = verify["status"] == "ok"
            require(verify["status"] in {"ok", "timeout", "oom", "error"}
                    and (not launched or verify["rc"] == 0), "verification")
    require(set(record["modes"]) == {"http"}, "interface")
    http = record["modes"]["http"]
    groups = http["queries"]
    count = plan["warm"] + 2
    require(set(groups) == set(plan["order"]) and all(len(g) == count for g in groups.values()), "call omission")
    # The client visits all queries in pass 1 before doing the second half.
    blocked = not launched
    for start in (0, count // 2):
        for key in plan["order"]:
            for sample in groups[key][start:start + count // 2]:
                status = sample["status"]
                require(status in {"completed", "wrong", "timeout", "oom", "error", "blocked"}, "HTTP state")
                require(not blocked or status == "blocked", "call after timeout or failed start")
                if status == "blocked":
                    require(blocked or http.get("status") in {"error", "oom", "timeout"}, "unexplained block")
                else:
                    require(positive(http.get("ready_ns")), "missing readiness")
                if status in {"timeout", "oom", "error"}:
                    require(positive(sample["elapsed_ns"]), "missing failure evidence")
                check_sample(sample, plan["references"][key])
                blocked = status in {"blocked", "timeout"}


def phases(groups):
    return dict(all=latency([s for g in groups for s in g]), first=latency([g[0] for g in groups]),
                second=latency([g[1] for g in groups]), warm=latency([s for g in groups for s in g[2:]]))


def summary(data):
    plan, records = data["plan"], data["records"]
    check_plan(plan)
    require(len(records) == plan["trials"] * 2, "start omission")
    previous = 0
    for i, record in enumerate(records):
        trial, slot = divmod(i, 2)
        arm = (plan["arms"][::-1] if trial % 2 else plan["arms"])[slot]
        require((record["trial"], record["slot"], record["arm"]) == (trial, slot, arm), "schedule")
        require(record["boot"] == plan["host"]["boot"] and previous <= record["start_ns"] < record["end_ns"],
                "boot change or overlapping starts")
        previous = record["end_ns"]
        check_start(record, plan)
    report = {}
    for arm in plan["arms"]:
        starts = [r for r in records if r["arm"] == arm]
        servers = [r["modes"]["http"] for r in starts]
        requests = [server["queries"] for server in servers]
        loaded = [r["build"] for r in starts if r["build"]["status"] == "ok"]
        report[arm] = dict(
            builds=dict(Counter(r["build"]["status"] for r in starts)),
            build_ms=[b["ns"] / 1e6 for b in loaded],
            store_bytes=[b["bytes"] for b in loaded],
            ready_ms=[s["ready_ns"] / 1e6 for s in servers if "ready_ns" in s],
            http=phases([group for q in requests for group in q.values()]),
            queries={k: phases([q[k] for q in requests]) for k in plan["order"]},
        )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--pack", type=Path)
    args = parser.parse_args()
    data = read(args.input)
    report = summary(data)
    if args.pack:
        body = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        with args.pack.open("xb") as stream:
            stream.write(gzip.compress(body, mtime=0))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
