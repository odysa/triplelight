"""Verify the sealed, compact observations and recompute all tabulated results."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import argparse
import ast
import json
import struct
from collections import Counter
from pins import E, ROOT, digest, distribution, encoded, manifest, read, sha, small
from study import LIMIT, KIT, OLD, Study, d, sources, tsv
import probes

ORDERS = ("PSO", "POS")
FIELDS = "i p n PSO POS".split()
METRICS = "bytes calls origin_pages image_pages".split()


def check_prior(failed, protocol):
    assert (
        failed["exit"] == 1
        and failed["status"] == protocol["original_status"] == "failed"
    )
    assert failed["reason"]["error"] == "AssertionError"
    rss = ast.literal_eval(failed["reason"]["reason"])
    assert rss == protocol["original_upper"]
    assert rss["combined_upper"] == rss["parent"] + rss["max_child"] == 3178790912
    assert rss["max_child"] > LIMIT == protocol["limit_exclusive"]


def workspace(usage):
    assert set(usage) == {"logical", "allocated"}
    assert all(type(v) == int and 0 < v < LIMIT for v in usage.values())
    return max(usage.values())


def gate(stages, tail):
    for row in stages:
        assert row["exit"] == 0
        assert all(
            type(row[k]) == int and row[k] > 0 for k in ("parent", "direct", "children")
        )
        assert row["parent"] <= tail["parent"] and row["children"] <= tail["children"]
    biggest = max(stages, key=lambda r: r["direct"])
    limit = tail["parent"] + max(tail["children"], biggest["direct"])
    assert limit < LIMIT
    return dict(
        parent=tail["parent"],
        children=tail["children"],
        direct_max=biggest["direct"],
        original_upper=tail["parent"] + tail["children"],
        strict_upper=limit,
        largest_direct_stage=biggest["stage"],
        phase_rss={t["stage"]: t["direct"] for t in stages},
        largest_stage_workspace=max(workspace(t["workspace"]) for t in stages),
    )


def charges(plans, packed):
    parts = Counter(directory=32 * (len(plans) + 1))
    rows = pack = decode = 0
    for p, t in zip(plans, packed, strict=True):
        assert t["mode"] == p["mode"] == "I"
        components = {
            k: t[k] for k in ("walk", "samples", "main", "tail", "hist_bytes")
        }
        components.update(prior_fixed=128, descriptor=64, axes=p["axes"])
        assert sum(components.values()) == t["actual"] <= p["frame_max"]
        parts.update(components)
        rows += p["n"]
        pack = max(pack, p["source"] + d.RESERVE)
        decode = max(decode, t["actual"] + 4 * (p["n"] + p["g"]) + d.RESERVE)
    size = sum(parts.values())
    assert max(size, pack, decode) < LIMIT
    return dict(
        bytes=size,
        triples=rows,
        frames=len(plans),
        charge_pack=pack,
        charge_audit=decode,
        components=dict(parts),
        modes=dict(
            F={},
            H={},
            I=dict(bytes=size - parts["directory"], frames=len(plans), triples=rows),
        ),
    )


def proof_check(s, comp, req):
    # Independently derive the new directory in predicate order. Each extent
    # depends on the actual measured histogram, never the planner maximum.
    data = bytearray()
    x = y = z = 0
    changes = []
    for i, (p, t, new) in enumerate(zip(s.a, s.pa, s.pb, strict=True)):
        length = t["actual"]
        if i in s.targets:
            old, stride = s.targets[i]
            assert old == p["R"] and new["R"] == stride
            q = (p["n"] - 1) // (1 << p["b"]) + 1
            cuts = (p["g"] - 1) // stride
            walk = 8 * cuts
            samples = ((q * (p["b"] + 1) * cuts + 63) // 64) * 8
            length += walk + samples - t["walk"] - t["samples"]
            assert new == dict(t, R=stride, walk=walk, samples=samples, actual=length)
            item = req["execute"][len(changes)]
            assert item["frame"] == i and item["body_bytes"] == length
            changes.append(
                dict(
                    frame=i,
                    source_offset=x,
                    subfile_offset=z,
                    virtual_offset=y,
                    bytes=length,
                    sha256=item["body_sha256"],
                )
            )
            z += length
        else:
            assert s.a[i] == s.b[i] and t == new
        data.extend(struct.pack("<4Q", p["p"], p["n"], y, length))
        x += t["actual"]
        y += length
    data.extend(struct.pack("<8s3Q", b"TLCRS001", len(s.a), s.rows, y))
    assert x + len(data) == s.before and z + 96 == s.pair
    assert y + len(data) == s.after == req["projected_full_bytes"]
    assert s.same + z == y and req["unchanged_frames"] == len(s.a) - 2
    assert comp == dict(
        directory_bytes=len(data),
        directory_sha256=digest(data),
        materialized_full=False,
        replaced=changes,
        old_sha256=s.old_sha,
        selected_sha256=req["expected_selected_sha256"],
        virtual_sha256=req["expected_virtual_sha256"],
        virtual_bytes=s.after,
    )


def ordered(s, key, records):
    # Replace just the observed frame rows in the original per-frame order
    # table. This recomputes the TABLE digest. Never concatenate SHA values
    # and call the result the digest of a triple stream.
    joined = []
    replaced = []
    for i, row in enumerate(s.truth):
        fresh = dict(row)
        if i in s.targets:
            for name in ORDERS:
                receipt = records[f"{key}/{i}/{name}.json"]
                assert receipt["body_bytes"] == 24 * int(row["n"])
                fresh[name] = receipt["digest"]
                assert fresh[name] == row[name], (i, name)
            replaced.append(dict(fresh, i=len(replaced)))
        joined.append(fresh)
    reference = KIT / "tiny" if s.tiny else OLD
    assert tsv(joined, FIELDS) == small(reference / "streams.tsv")
    combined = records[key + "/combined-orders.json"]
    rows = sum(int(r["n"]) for r in replaced)
    assert (
        combined["rows"] == rows
        and combined["bytes_per_order"] == 24 * rows
        and combined["predicates"] == 2
    )
    assert all(len(bytes.fromhex(combined[k])) == 32 for k in ORDERS)
    return tsv(replaced, FIELDS)


def cost_rows(s, log):
    raw = [json.loads(line) for line in small(log).splitlines()]
    buckets = {}
    for case, row in zip(probes.schedule(s), raw, strict=True):
        assert row["case"] == case and set(row) == {"case", "A", "B"}
        assert row["A"]["answer"] == row["B"]["answer"]
        for arm in ("A", "B"):
            info = row[arm]
            assert set(info) == set(METRICS) | {"regions", "answer"}
            assert len(bytes.fromhex(info["answer"])) == 32
            assert set(info["regions"]) <= set(
                "headers axes histogram walk samples main".split()
            )
            assert (
                info["regions"]["headers"] == 264 and min(info["regions"].values()) >= 0
            )
            assert all(type(info[m]) == int and info[m] > 0 for m in METRICS)
            assert sum(info["regions"].values()) == info["bytes"] <= 32 << 20
            assert info["calls"] <= 65536
        buckets.setdefault((case["frame"], case["op"]), []).append(row)
    assert len(buckets) == 8 and len(raw) == 192
    for (i, op), group in buckets.items():
        assert len(group) == 24
        for metric in METRICS:
            a, b = ([r[k][metric] for r in group] for k in ("A", "B"))
            change = [v - u for u, v in zip(a, b, strict=True)]
            line = dict(
                frame=i,
                op=op,
                metric=metric,
                n=len(a),
                larger=sum(v > 0 for v in change),
                ties=change.count(0),
                smaller=sum(v < 0 for v in change),
            )
            for tag, v in (("A", a), ("B", b), ("delta", change)):
                ordered_values = sorted(v)
                for q, pos in (("p50", 11), ("p95", 22), ("max", 23)):
                    line[tag + "_" + q] = ordered_values[pos]
                line[tag + "_sum"] = sum(v)
            yield line


def study_receipts(s, key, records, req, failed, artifacts):
    old = failed[key]
    design = old["registration.json"]["design"]
    assert design["storage"] == s.design()
    if not s.tiny:
        assert design == read(E / "design.json")
    roster = json.dumps(
        list(probes.schedule(s)), sort_keys=True, separators=(",", ":")
    ).encode()
    assert design["navigation"] == req["probe_schedule"]
    assert digest(roster) == req["probe_schedule"]["cases_sha256"]
    assert (
        req["probe_schedule"]["pairs"] == 192
        and req["probe_schedule"]["per_frame_and_operation"] == 24
    )
    assert (
        req["total_rows"] == s.rows
        and req["baseline_sha256"] == s.old_sha
        and req["input_sha256"] == s.seg_sha
    )
    get = lambda name: records[key + "/" + name + ".json"]
    proof_check(s, get("composition"), req)
    streams = ordered(s, key, records)
    pair = charges(s.selected, s.audit)
    assert old["charges.json"] == pair
    assert pair["triples"] + req["inherited_rows"] == s.rows
    assert get("result") == dict(
        fresh_body_pair_sha256=get("composition")["selected_sha256"],
        inherited_rows_per_order=req["inherited_rows"],
        recomputed_rows_per_order=pair["triples"],
        probes=192,
        virtual_bytes=s.after,
        virtual_sha256=get("composition")["virtual_sha256"],
        status="awaiting global resource gate",
    )
    log = E / (key + ".jsonl")
    assert sha(log) == req["prior_probe_log_sha256"]
    assert get("navigation") == probes.summarize(s, log)
    artifacts[key + "/probes.jsonl"] = sha(log)
    prior = {
        "audit.err": b"",
        "pack.err": b"",
        "candidate.tsv": s.candidate,
        "subset.tsv": s.chosen,
        "charges.json": encoded(pair),
        "composition.json": encoded(get("composition")),
        "navigation.json": encoded(get("navigation")),
        "pack.tsv": tsv(s.audit, d.ACTUAL),
        "probes.jsonl": small(log),
        "registration.json": encoded(old["registration.json"]),
        "selected-orders.json": encoded(get("combined-orders")),
        "streams.tsv": streams,
    }
    assert {k: digest(v) for k, v in prior.items()} == failed["files"][key]
    for slot, (i, expected) in enumerate(zip(s.targets, req["execute"], strict=True)):
        prefix = f"{key}/{i}/"
        item = lambda name: records[prefix + name + ".json"]
        p, t = dict(s.selected[slot], i=0), dict(s.audit[slot], i=0)
        plan_hash = digest(tsv([p]))
        artifacts[prefix + "one.tsv"] = plan_hash
        artifacts[prefix + "pack.stdout"] = digest(tsv([t], d.ACTUAL))
        billed = charges([p], [t])
        assert item("charges") == billed
        eq = item("equality")
        assert eq["bytes"] == billed["bytes"] == expected["physical_bytes"]
        assert len(bytes.fromhex(eq["one"])) == 32
        assert expected == dict(
            frame=i,
            rows=p["n"],
            body_bytes=t["actual"],
            body_sha256=eq["body"],
            plan_sha256=plan_hash,
            charge_pack=t["charged"],
            charge_audit=billed["charge_audit"],
            physical_bytes=t["actual"] + 64,
            **{name: s.truth[i][name] for name in ORDERS},
        )
        assert item("request") == dict(
            frame=i,
            expected=expected,
            plan=plan_hash,
            auditor=old["registration.json"]["auditor"],
            encoder=records["build/built.json"]["exe"],
        )
        release = item("release")
        assert (
            release["checked"] == digest(encoded(eq))
            and workspace(release["workspace"]) >= eq["bytes"]
        )
        for name in ("audit.usage", "pack.usage"):
            assert item(name)["workspace"]["logical"] >= eq["bytes"]
    return list(cost_rows(s, log))


def verify():
    origin = read(OLD / "verified.json")
    assert origin["hashes"] == {name: sha(OLD / name) for name in origin["hashes"]}
    assert (
        origin["orders"] == read(OLD / "orders.json")
        and origin["orders"]["rows"] == 1253567798
    )
    assert origin["orders"]["bytes_per_order"] == 24 * 1253567798
    cert = read(E / "finished.json")
    registration = read(E / "registration.json")
    protocol = registration["protocol"]
    failed = read(E / "failed.json")
    records = read(E / "records.json")
    check_prior(failed, protocol)
    assert cert["status"] == "passed" and 0 < workspace(cert["before_receipt"]) < LIMIT
    assert cert["code"] == registration["code"] == sha(E / "split.seal")
    pair = manifest(E / "pair.seal")
    single = manifest(E / "split.seal")
    assert all(sha(ROOT / file) == pair[file] for file in ("probes.py", "splice.py"))
    assert pair["selector.rs"] == sha(ROOT / "pair.rs") and single[
        "selector.rs"
    ] == sha(ROOT / "single.rs")
    assert digest(encoded(protocol)) == single["protocol.json"]
    assert single["previous.sha256"] == protocol["prior"]
    assert (
        pair["preregister.json"]
        == sha(E / "design.json")
        == protocol["original_design"]
    )
    artifacts = {k: digest(encoded(v)) for k, v in records.items()}
    artifacts["registration.json"] = sha(E / "registration.json")
    build = records["build/built.json"]
    assert (
        protocol["isolation_sources"]
        == build["sources"]
        == {n: digest(v) for n, v in sources("single").items()}
    )
    assert failed["build"]["sources"] == {
        n: digest(v) for n, v in sources("pair").items()
    }
    assert (
        protocol["toolchain"] == failed["build"]["compiler"] == sha(E / "compiler.txt")
    )
    assert failed["build"]["base_note"] == sha(KIT / "tiny/NOTE")
    assert protocol["auditor"] == read(KIT / "tiny/passed.json")["exe"]
    for key in ("tiny", "full"):
        first = failed[key]["registration.json"]
        assert (
            first["adapter"] == failed["build"]["exe"]
            and first["auditor"] == protocol["auditor"]
        )
        assert first["seal"] == sha(E / "pair.seal")
    artifacts.update({"build/" + name: ref for name, ref in build["sources"].items()})
    artifacts["build/toolchain.stdout"] = protocol["toolchain"]
    artifacts["build/compiler.stdout"] = digest(b"")
    artifacts["build/one"] = build["exe"]  # Historical binary commitment only.
    stages = []
    for name in protocol["stages"]:
        r = records[name + ".usage.json"]
        assert name == r["stage"]
        stages.append(r)
        artifacts[name + ".err"] = digest(b"")
    assert len(set(protocol["stages"])) == len(stages) == 10
    counters = records["memory.json"]
    stats = gate(stages, counters["tail"])
    assert counters["summary"] == cert["summary"] == stats
    for key in ("tiny", "full"):
        rows = study_receipts(
            Study(key == "tiny"),
            key,
            records,
            protocol["studies"][key],
            failed,
            artifacts,
        )
    # Every named file commitment is accounted for. Only the historical
    # executable is represented by its digest instead of reconstructed bytes.
    assert artifacts == cert["artifacts"], sorted(
        set(artifacts) ^ set(cert["artifacts"])
    )
    return tsv(rows, tuple(rows[0]))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--test", action="store_true")
    args = cli.parse_args()
    distribution()
    assert verify() == small(ROOT / "costs.tsv")
    if args.test:
        from tests import negative

        negative()
    print(
        "Checked both orders, 8,604 frame lengths, the failed gate, the split gate and 192 paired probes."
    )


if __name__ == "__main__":
    main()
