#!/usr/bin/env python3
"""Pack or verify one complete local schedule, then derive metrics without dropping failures."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
import math
import re
from pathlib import Path
from statistics import median

from inputs import ARMS, BUILD, MODES, POLICY, digest, pos_magic, texts

STATES = {"completed", "timeout", "oom", "error", "wrong", "blocked", "unverified", "no_reference"}


def require(statement, why):
    if not statement:
        raise ValueError(why)


def reverse_budget(arm, build):
    expected = BUILD.get(arm, {}).get("TL_POS_REVERSE_BP")
    if expected is None:
        require("reverse" not in build, "unexpected reserve")
        return
    fee = build.get("reverse")
    require(isinstance(fee, dict) and fee.keys() ==
            {"bp", "baseline", "cap", "eligible", "retained", "extra", "donor_removed"}
            and all(type(n) is int and 0 <= n < 1 << 64 for n in fee.values()), "reserve fields")
    before, delta = fee["baseline"], fee["extra"]
    require(fee["bp"] == int(expected) and before >= 56 and before + delta == build["files"]["pos"]
            and delta <= fee["cap"] == before * int(expected) // 10000, "serialized POS reserve")
    # Each eligible slot was a 36 byte entry and a 22 byte reference.
    require(fee["retained"] <= fee["eligible"] <= (before - 56) // 58
            and ((fee["retained"] == delta == fee["donor_removed"] == 0)
                 or (0 < 5 * fee["retained"] <= delta < fee["donor_removed"] <= 65535 * fee["retained"])),
            "reserve frame counts")


def decode(body):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate JSON field")
        return obj
    return json.loads(body, object_pairs_hook=unique)


def pack(path):
    return dict(plan=decode((path / "plan.json").read_bytes()),
                records=[decode(file.read_bytes()) for file in sorted(path.glob("*-*-*/result.json"))])


def read(path):
    if path.is_dir():
        return pack(path)
    return decode(gzip.decompress(path.read_bytes()))


def signature(value, length=64):
    return isinstance(value, str) and len(value) == length and bool(re.fullmatch(r"[a-f0-9]+", value))


def positive(n):
    return type(n) is int and n > 0


def typed(value):
    return (isinstance(value, list) and len(value) == 2 and type(value[0]) is int
            and value[0] >= 0 and signature(value[1]))


def check_sample(s, ref):
    status = s["status"]
    require(status in STATES, "unknown outcome")
    if status in ("completed", "wrong", "no_reference"):
        require(positive(s["ns"]) and signature(s["raw"]) and positive(s["size"]), "response evidence")
        require(typed(s["typed"]), "typed answer signature")
        require((status == "no_reference") == (ref["status"] != "ok"), "reference status")
        if ref["status"] == "ok":
            require((status == "completed") == (s["typed"] == ref["typed"]), "strict ARQ verdict")
    else:
        require(s.keys().isdisjoint({"typed", "raw", "size", "bag", "rows"}), "discarded verdict")


def check(data):
    p = data["plan"]
    arms = p["arms"]
    queries = texts(p["suite"])
    require(queries and set(arms) <= ARMS.keys(), "unknown query suite or arm")
    require(all(positive(p[k]) for k in ("lines", "source_bytes", "threads", "build_mib", "cache_mib",
                                         "timeout_s", "batch_timeout_s", "warm", "trials")), "positive inputs")
    if p["version"] >= 4:
        require(p["build_env"] == {a: BUILD.get(a, {}) for a in arms}, "build controls")
    else:
        require(not set(arms) & BUILD.keys(), "missing build controls")
    if p["version"] >= 3:
        require(p["policy"] == {a: POLICY.get(a) for a in arms}, "physical controls")
    else:
        require(not set(arms) & POLICY.keys(), "missing physical controls")
    for release in ("main", "candidate"):
        require(signature(p[release]["commit"], 40) and
                all(signature(p[release][key]) for key in ("server", "embedded")), "release identity")
    require(signature(p["host"]["boot"]) and signature(p["source"]), "host and input binding")
    if p["distinct"] is not None:
        require(positive(p["distinct"]) and p["distinct"] <= p["lines"], "triple count")
    if p["version"] >= 2:
        require(p["warm"] % 2 == 0, "paired schedule")
    require(p["version"] in (1, 2, 3, 4) and p["lines"] > 0 and p["source_bytes"] > 0, "input")
    require(p["trials"] >= 1 and len(data["records"]) == p["trials"] * len(arms) > 0, "missing start")
    require(set(p["modes"]) <= set(MODES) and len(p["modes"]) == len(set(p["modes"])) > 0, "modes")
    require(len(set(arms)) == len(arms) and p["plan"] == {a: list(ARMS[a]) for a in arms}, "arms")
    require(p["warm"] >= 1 and p["order"] == list(queries) and set(p["references"]) == set(queries), "queries")
    for key, query in queries.items():
        ref = p["references"][key]
        require(ref["query"] == digest(query.encode()), "query drift")
        require(ref["status"] in {"ok", "missing", "timeout", "error", "oom"}, "ARQ outcome")
        if ref["status"] == "ok":
            require(signature(ref["wire"]) and typed(ref["typed"]), "ARQ signature")
        else:
            require(ref.keys().isdisjoint({"wire", "typed", "bag"}), "discarded ARQ verdict")
        require(ref["ordered"] == ("ORDER BY" in query.upper()), "order policy")
    # Re-exports of identical bytes must agree across trial, arm and interface.
    lengths, answers = {}, {}
    for ref in p["references"].values():
        if ref["status"] == "ok":
            answers[ref["wire"], ref["ordered"]] = ref["typed"]
    previous = 0
    for i, r in enumerate(data["records"]):
        trial, slot = divmod(i, len(arms))
        arm = (arms[::-1] if trial % 2 else arms)[slot]
        require((r["trial"], r["slot"], r["arm"]) == (trial, slot, arm), "schedule")
        require(r["boot"] == p["host"]["boot"], "boot")
        require(previous <= r["start_ns"] < r["end_ns"], "overlap")
        previous = r["end_ns"]
        require(set(r["modes"]) == set(p["modes"]), "mode omission")
        b = r["build"]
        require(b["status"] in {"ok", "oom", "error", "timeout", "format_error"}, "build status")
        success = b["status"] == "ok"
        require(not success or b["rc"] == 0, "build exit")
        require(success == ("verify" in r), "verification after build")
        if success:
            reverse_budget(arm, b)
            expected = {"": "RDFIDX05", "all": "RDFIDX06", "stratified": "RDFIDX07"}
            if p["version"] >= 4:
                require(b["pos_magic"] == pos_magic(arm), "POS encoding")
            require(b["index"] == expected[ARMS[arm][1]], "codec")
            require(b["snapshot"] == ("RDFSNAP8" if ARMS[arm][0] else "RDFSNAP6"), "snapshot")
            require(signature(b["manifest"]) and all(positive(n) for n in b["files"].values()),
                    "manifest and size census")
            require(b["bytes"] == sum(b["files"].values()) > 0, "store total")
            require(0 <= b["scratch_bytes"] <= b["visible_bytes"], "visible scratch")
            require(set(b["files"]) >= {"MANIFEST", "spo", "pso", "pos", "osp", "dictionary.unified"},
                    "base files")
            require(("values" in b["files"]) == bool(ARMS[arm][0]), "census")
            require(all(positive(b[k]) for k in ("ns", "peak_rss", "samples")), "build metrics")
            require(r["verify"]["status"] in {"ok", "timeout", "error", "oom"}, "verify status")
            success = r["verify"]["status"] == "ok"
            require(not success or r["verify"]["rc"] == 0, "verify exit")
        total_ns = b["ns"] + r.get("verify", {}).get("ns", 0)
        for mode, output in r["modes"].items():
            require(set(output["queries"]) == set(queries), "query omission")
            if "side_files" in output:
                side = output["side_files"]
                require(mode != "http" and positive(side.get("CURRENT")) and
                        all(type(n) is int and n >= 0 for n in side.values()), "embedded side files")
            if output.get("status") == "ok":
                require(output.get("rc") == 0 and positive(output.get("peak_rss")), "native exit")
            if any("typed" in s for calls in output["queries"].values() for s in calls):
                if mode == "http":
                    require(positive(output.get("ready_ns")), "HTTP readiness")
                else:
                    require(output.get("status") in {"ok", "oom", "timeout", "error"}, "native process")
                    require("side_files" in output, "embedded byte census")
            for key, calls in output["queries"].items():
                require(len(calls) == p["warm"] + 2, "call omission")
                for j, s in enumerate(calls):
                    require(success or s["status"] == "blocked", "unverified launch")
                    ref = p["references"][key]
                    check_sample(s, ref)
                    repeated = p["version"] == 1 and mode != "http" and j > 0 and "typed" in s
                    require(s.get("repeated", False) is repeated, "repetition marker")
                    if repeated:
                        require(s["raw"] == calls[0].get("raw"), "repeated fingerprint")
                    if "typed" in s:
                        raw = s["raw"]
                        require(lengths.setdefault(raw, s["size"]) == s["size"], "response size changed")
                        identity = (raw, ref["ordered"])
                        require(answers.setdefault(identity, s["typed"]) == s["typed"], "response digest changed")
                        if p["version"] >= 2 and mode != "http":
                            require(type(s["rows"]) is int and s["rows"] == s["typed"][0], "native export")
                        total_ns += s["ns"]
            if mode == "http" and p["version"] >= 2:
                check_http_order(output, p, success)
        require(total_ns <= r["end_ns"] - r["start_ns"], "impossible serial durations")


def check_http_order(output, plan, launched):
    # The client visits every query once per pass, stopping on timeout.
    stop = not launched
    half = (plan["warm"] + 2) // 2
    for start in (0, half):
        for key in plan["order"]:
            for call in output["queries"][key][start:start + half]:
                status = call["status"]
                require(not stop or status == "blocked", "HTTP call after stop")
                if status == "blocked":
                    require(stop or output.get("status") in ("error", "timeout", "oom"), "unexplained block")
                if status in ("timeout", "oom", "error"):
                    require(positive(call.get("elapsed_ns")), "missing HTTP failure evidence")
                stop = status in ("timeout", "blocked")


def latency(calls):
    """Compute verified service rate and percentiles, counting every scheduled outcome."""
    times = sorted(c["ns"] for c in calls if c["status"] == "completed")
    report = dict(attempts=len(calls), outcomes=dict(Counter(c["status"] for c in calls)))
    if times:
        report.update({f"p{pct}_ms": times[math.ceil(len(times) * pct / 100) - 1] / 1e6
                       for pct in [50, 95, 99]})
        report.update(query_qps=len(times) * 1e9 / sum(times), sum_ms=sum(times) / 1e6)
    return report


def summary(data):
    check(data)
    plan = data["plan"]
    by_arm = defaultdict(list)
    for record in data["records"]:
        by_arm[record["arm"]].append(record)
    result = {}
    for arm, starts in by_arm.items():
        builds = [r["build"] for r in starts if r["build"]["status"] == "ok"]
        measurements = dict(builds=dict(Counter(r["build"]["status"] for r in starts)),
                            verified=sum(r.get("verify", {}).get("status") == "ok" for r in starts))
        if builds:
            measurements.update(bytes=[b["bytes"] for b in builds],
                                bytes_per_input=median(b["bytes"] for b in builds) / plan["lines"],
                                input_per_s=plan["lines"] * 1e9 / median(b["ns"] for b in builds),
                                peak_rss=max(b["peak_rss"] for b in builds),
                                peak_visible_scratch=max(b["scratch_bytes"] for b in builds))
            if plan["distinct"]:
                measurements["bytes_per_triple"] = median(b["bytes"] for b in builds) / plan["distinct"]
                measurements["triples_per_s"] = plan["distinct"] * 1e9 / median(b["ns"] for b in builds)
        for mode in plan["modes"]:
            qs = [r["modes"][mode]["queries"] for r in starts]
            calls = [c for q in qs for c in q.values()]
            measurements[mode] = dict(all=latency([s for c in calls for s in c]),
                                      first=latency([c[0] for c in calls]),
                                      warm=latency([s for c in calls for s in c[2:]]),
                                      query_ms={})
            for key in plan["order"]:
                warm = [s for q in qs for s in q[key][2:]]
                if all(s["status"] == "completed" for s in warm):
                    measurements[mode]["query_ms"][key] = median(s["ns"] for s in warm) / 1e6
        result[arm] = measurements
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--pack", type=Path)
    args = parser.parse_args()
    data = read(args.input)
    report = summary(data)
    if args.pack:
        with args.pack.open("xb") as out:
            out.write(gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":")).encode(), mtime=0))
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
