"""Replay the fixed, redacted WDBench Oxigraph qualification and its diagnostic."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "results"
OUT = RESULTS / "wd-linux-oxigraph-01"
FORMAT = "wdbench-oxigraph-qualification-v1"
RECORD = "47bd9d4b80955d505681c25218a6aee6d6787b59b98553f9f8963a5e0145e10c"
TABLES = "c925c0d83f7191eed78907bef1839240f8e8e674a1148379de11d3f9fecb5854"
MAPPING = "27ca309319c4a0b099924f1a90e5c41442b5a8a3472235718bd34eac270f443f"
ROSTER = "acf975ecd66ded172658fc488fd89b431630030f9f056112fe9ba6454e256930"
BINARY = "0798be325c7dde0faa58392435653736b67bf4c7b897d39267feb20e4d740ae2"
LEDGER = "0d711113f4ff7fb86c9f110de8e6c25ede0252df1943c73828553653c965a523"
PRIOR = "444db05274edba7dc637b58b0d37c34ca3f5b6e9bf56817e186f3c33634ba553"
INPUT = "ceabddb9b413f3cefcf9037f688be19ff6aac4af7fb89e8c567733731f00c3ce"
TOTAL = 1_253_567_798
SIZE = 155_529_732_903
CAP = 12 << 30
PLAN = (1, 4, 16, 64) + (128,) * 290 + (110,)
MIME = "application/sparql-results+json"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(obj, *, pretty=False):
    return (json.dumps(obj, sort_keys=True, indent=2 if pretty else None, allow_nan=False) + "\n").encode()


def decode(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate JSON member")
        return obj

    obj = json.loads(raw, object_pairs_hook=unique)
    encode(obj)
    return obj


def read(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 131072,
            "missing, linked or oversized metadata")
    return path.read_bytes()


def anchors(record):
    raw = read(HERE / "variant.json")
    require(sha(raw) == MAPPING and sha(read(RESULTS / "wd-linux-full-01" / "roster.json")) == ROSTER,
            "mapping or workload changed")
    graph = decode(raw)
    require(graph["expected_triples"] == TOTAL and record["graph"] == dict(
        dataset=graph["dataset"], graph_variant=graph["variant"], mapping_sha256=MAPPING,
        source_hdt_sha256=graph["hdt_sha256"]), "wrong graph variant")
    require(record["roster"] == ROSTER and record["binary"] == BINARY
            and record["engine"] == "oxigraph 0.5.14", "wrong workload or program")


def memory(counters):
    require(0 < counters["current_bytes"] <= counters["peak_bytes"] == CAP and
            counters["max_events"] > 0 and counters["oom"] == counters["oom_kill"] == 0,
            "pressure counters")
    require(all(counters[k] is None for k in ("rss_bytes", "hwm_bytes", "read_bytes", "write_bytes")),
            "unavailable resource counter filled in")


def attempt(item, retry, feed):
    require(not {"count", "mapped_witnesses"}.intersection(item), "missing checks were backfilled")
    expected = ("verification_failed", "verify_count", "ValueError", 0) if retry else (
        "load_failed", "stream", "BrokenPipeError", 1)
    require(tuple(item[k] for k in ("status", "phase", "error_type", "exit_code")) == expected
            and item["service"]["exit"] == 1 and item["accepted"] is False, "load outcome changed")
    require(item["nofile_soft"] == (65536 if retry else None)
            and item["limits"] == dict(growth_gib=232 if retry else 256, reserve_gib=40,
                                        wall_s=21600, verify_s=3600), "different launch bounds")
    require(0 < item["wall_ns"] < 21600 * 10**9 and item["service"]["duration_ns"]
            >= item["wall_ns"] + (item["verify_ns"] or 0), "load clocks")
    memory(item["resources"])
    disk = item["disk"]
    limit = item["limits"]["growth_gib"] << 30
    require(disk["stop"] is None and disk["reserve_met"] and disk["samples"] > 0
            and disk["peak"]["logical"] > 0 and disk["peak"]["files"] > 0
            and 0 < disk["peak"]["allocated"] <= limit and 0 < disk["free_drop"] <= limit,
            "disk observation")
    observed = item["feed"]
    if retry:
        require(all(observed[k] == feed[k] for k in ("rows", "bytes", "sha256"))
                and observed["sent"] == SIZE and item["load_sha256"] == PRIOR and item["store"]["files"] > 0
                and 0 < item["verify_ns"] < 3600 * 10**9, "retry transfer")
        memory(item["verifier"])
    else:
        require((observed["rows"], observed["bytes"], observed["sent"]) ==
                (783001235, 100626432000, 100626382848) and observed["sha256"] != feed["sha256"]
                and item["verify_ns"] is item["verifier"] is item["store"] is None, "incomplete transfer")
    require((observed["mapped_objects"], observed["mapped_triples"]) == ((55, 56) if retry else (54, 55)),
            "mapped feed counts")
    return dict(status=item["status"], driver_exit=item["service"]["exit"], child_exit=item["exit_code"],
                read_ahead_bytes=observed["bytes"]-observed["sent"], unseen_rows=TOTAL-observed["rows"],
                unsent_bytes=SIZE-observed["sent"], sampled_allocated_bytes=disk["peak"]["allocated"],
                loader_peak_bytes=item["resources"]["peak_bytes"], count=None)


def recount(data, store):
    setup, response = data
    require(set(setup) == {"exit", "duration_ns", "reason", "responses"}
            and setup["exit"] == 1 and setup["reason"] == "missing_grace"
            and setup["responses"] == 0 and response["service"]["exit"] == 0, "recount attempts")
    http = response["http"]
    require(http["http"] == 200 and http["bytes"] == 148 and http["content_type"] == MIME
            and 0 < http["ns"] < response["service"]["duration_ns"], "recount HTTP")
    memory(response["resources"])
    require(response["prior"] == PRIOR and response["store"] == store and response["post_match"]
            and response["result"]["expected"] == TOTAL and response["result"]["match"] is False,
            "wrong recount inventory or verdict")
    actual = response["result"]["actual"]
    require(type(actual) is int and 0 < actual < TOTAL, "original count failure hidden")
    literal = dict(type="literal", value=str(actual), datatype="http://www.w3.org/2001/XMLSchema#integer")
    body = json.dumps({"head": {"vars": ["n"]}, "results": {"bindings": [{"n": literal}]}},
                      separators=(",", ":")).encode()
    require(len(body) == http["bytes"] and sha(body) == response["response_sha256"],
            "numeric count body changed")
    return actual


def surrogate(data):
    distinct, language, strings, typed, ntypes = data["census"]
    require(distinct == language+strings+typed and sum(data["terms"].values()) == typed
            and ntypes == len(data["terms"]) == 4, "distinct terms")
    rows, occurrences, groups, repeated, emitted = data["scan"]
    require(rows == TOTAL and 0 < repeated < groups <= occurrences <= rows
            and occurrences == groups-repeated+emitted and emitted >= 2*repeated
            and data["emitted"] == emitted and data["dump_rows"] == [emitted, data["count"]],
            "surrogate coverage")
    obs = data["comparison"]
    table = obs["by_type"]
    require(obs["keys"] == repeated and set(table) == set(data["terms"]) ==
            {"decimal", "dateTime", "wkt", "math"}, "type roster")
    for name, m in table.items():
        require(all(type(v) is int and v >= 0 for v in m.values())
                and m["source"] == m["identical"] + m["only_source"] and
                m["native"] == m["identical"] + m["only_native"] == data["native"][name] and
                m["deficit"] == m["source"]-m["native"], "term partition")
        if name != "decimal":
            require(m["only_source"] == m["only_native"] == 0, "nondecimal mismatch")
    require([sum(t[k] for t in table.values()) for k in ("source", "native")] == data["dump_rows"],
            "comparison totals")
    d = table["decimal"]
    require(d["missing_values"] == d["added_values"] == d["native_aliases"] ==
            d.get("outside_decimal_grammar", 0) == 0, "decimal values changed")
    require(obs["classes"] == {"2": 39666, "3": 3}, "class sizes")
    loss = sum((int(size)-1)*n for size, n in obs["classes"].items())
    require(emitted-data["count"] == loss == d["deficit"] == d["source_aliases"]
            and obs["exact_groups"]+d["changed_groups"] == repeated, "alias accounting")
    keys, original, native = data["selection"]
    require(keys == obs["collision_groups"] <= sum(obs["classes"].values()) <= native
            and keys <= d["changed_groups"] and original-native == loss
            and data["mapping"][0] == keys and data["mismatches"] == 0, "selection link")
    return dict(source=emitted, loaded=data["count"], groups=repeated, changed=d["changed_groups"],
                changed_without_loss=d["changed_groups"]-keys, affected=keys, deficit=loss,
                progress_minus_count=data["last_progress"]-data["count"])


def bounds(keys, rows, loss):
    # t tripletons imply loss - 2t doubletons. The loss - t colliding
    # classes cover at least keys groups and fit into rows native values.
    return max(0, loss-rows), min(loss-keys, loss//2)


def direct(data, probe, actual):
    batches = data["batches"]
    require(len(batches) == len(PLAN), "batch roster")
    groups = source = rows = body = lo = hi = 0
    for i, (b, width) in enumerate(zip(batches, PLAN, strict=True)):
        require(set(b) == {"index", "input", "rows", "keys", "raw_bytes", "matched"}
                and all(type(n) is int for n in b.values()), "unexpected batch fields")
        require(b["index"] == i and b["keys"] == b["matched"] == width
                and b["rows"] >= width and 0 < b["raw_bytes"] <= 16 << 20, "batch coverage")
        a, z = bounds(width, b["rows"], b["input"]-b["rows"])
        require(a <= z, "impossible multiplicities")
        lo += a
        hi += z
        groups += width
        source += b["input"]
        rows += b["rows"]
        body += b["raw_bytes"]
    require(lo <= probe["comparison"]["classes"]["3"] <= hi, "global multiplicities")
    require(sha(b"".join(map(encode, batches))) == LEDGER and [groups, source, rows] == probe["selection"],
            "different ledger or selection")
    counts = dict(keys=groups, input=source, rows=rows, replay_match=groups, input_match=0)
    require(data["worker"] == dict(counts, source=INPUT) and data["service"]["exit"] == 0,
            "direct outcome")
    require(data["audit"] == dict(counts=counts, shapes=probe["comparison"]["classes"],
            batches=len(PLAN), total_deficit=TOTAL-actual, lines_sha256=LEDGER), "audit disagreement")
    require(TOTAL-source == actual-rows >= 0, "unexplained count difference")
    return dict(batches=len(batches), groups=groups, body_bytes=body, source=source, observed=rows,
                surrogate_matches=counts["replay_match"], source_matches=counts["input_match"],
                remaining_source=TOTAL-source, remaining_observed=actual-rows)


def replay(record):
    require(record["schema"] == FORMAT and sha(encode(record["commitments"])) == TABLES, "source pins")
    anchors(record)
    require(record["commitments"]["surrogate"]["excluded"]["inputs.jsonl"] == INPUT,
            "selection digest")
    require(record["planned"] == dict(gate=dict(cases=30, checked=14), full=dict(cases=2658, checked=1080)),
            "workload scope")
    feed = record["prepared"]["exported"]
    require((feed["rows"], feed["bytes"]) == (TOTAL, SIZE) and
            record["prepared"]["compressed_bytes"] == 11084724281, "feed dimensions")
    require(len(record["prefixes"]) == 3 and all(s["count"] == 4_000_000 and s["exit"] == 0
            for s in record["prefixes"]), "prefix outcome")
    first = attempt(record["first"], False, feed)
    retry = attempt(record["retry"], True, feed)
    actual = recount(record["recounts"], record["retry"]["store"])
    reduced = surrogate(record["surrogate"])
    checked = direct(record["direct"], record["surrogate"], actual)
    require(TOTAL-actual == reduced["deficit"], "deficit differs from the surrogate")
    workload = {k: dict(assigned=v["cases"], references=v["checked"], issued=0, comparisons=0,
                        blocked=v["cases"], latency=None, throughput=None) for k, v in record["planned"].items()}
    return dict(qualified=False, first=first, retry=retry, expected=TOTAL, diagnostic_count=actual,
                deficit=TOTAL-actual, surrogate=reduced, direct=checked, workload=workload)


def unpack(raw):
    # Bound decompression and pin the decoded bytes across gzip implementations.
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
        plain = f.read(131073)
    require(len(plain) <= 131072 and sha(plain) == RECORD, "record SHA-256")
    return decode(plain)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", help="also check the exact compressed bytes")
    args = parser.parse_args()
    raw = read(OUT / "receipts.json.gz")
    if args.sha256 is not None:
        require(sha(raw) == args.sha256, "archive SHA-256")
    result = replay(unpack(raw))
    require(encode(result, pretty=True) == read(OUT / "report.json"), "report drift")
    print("Verified. Control excluded. Selected groups", result["direct"]["groups"],
          "decimal deficit", result["deficit"], "workload requests 0.")


if __name__ == "__main__":
    main()
