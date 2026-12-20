#!/usr/bin/env python3
r"""Check CSV and TSV exports and compare their full HTTP drains on Linux.

RAYON_NUM_THREADS=4 python3 bench/vldb/delimited_http.py bin/a bin/b out.json \
    --uba100 stores/uba --watdiv100 stores/watdiv --synthetic-lubm stores/lubm

Supply one or more immutable build-disk bases. Each query first runs over
JSON in an untimed baseline process. A checked typed multiset anchors the
answer. Python then derives CSV and TSV digests in the observed row order.
All cases project only bound IRIs, including duplicate rows. These queries
have no ORDER BY and this comparison requires deterministic row order.
Allow several GiB of client memory to decode the largest JSON answer.

Measure one stats-off server per ABBA start, two warmups then five samples.
Wall time includes a new loopback connection through the last body byte.
Hashes, content-type checks and typed verification occur outside timing.
Server CPU includes startup and warmups. The filesystem cache can be warm.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import time
from urllib.parse import urlencode, urlsplit

from http_cost import ANSWERS, drain, measure
from modes import sha256
from run_queries import canonical, load_queries, server

BENCH = Path(__file__).resolve().parents[1]
Q9 = "lubm_q9_triangle_wcoj"
LABELS = {"uba100": "LUBM Q14", "watdiv100": "WatDiv C3", "synthetic_lubm": Q9}
TYPED = {
    "uba100": [795970, "dc05cbd8def83967cc7132829f4560f5c84f4476636b8a39fd54947d483cdbe1"],
    "watdiv100": [400734, "c979dee1c31063804d74421492714221813900c0f96e45fc201e6846f10d41fc"],
    "synthetic_lubm": ANSWERS[Q9],
}


class Digest:
    """A text sink for the standard CSV writer."""
    def __init__(self):
        self.hash = hashlib.sha256()

    def write(self, text):
        self.hash.update(text.encode("utf-8"))


def expected_wires(body, expected):
    if canonical(body, False) != expected:
        raise RuntimeError("typed answer mismatch in baseline JSON")
    data = json.loads(body)
    names = data["head"]["vars"]
    csv_sink, tsv = Digest(), Digest()
    writer = csv.writer(csv_sink)
    writer.writerow(names)
    tsv.write("\t".join("?" + v for v in names) + "\n")
    columns = set(names)
    for row in data["results"]["bindings"]:
        if row.keys() != columns or any(t["type"] != "uri" for t in row.values()):
            raise RuntimeError("expected fully bound IRI columns")
        values = [row[v]["value"] for v in names]
        writer.writerow(values)
        tsv.write("\t".join("<" + v + ">" for v in values) + "\n")
    return {"text/csv": csv_sink.hash.hexdigest(),
            "text/tab-separated-values": tsv.hash.hexdigest()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--runs", type=int, default=5)
    for key in TYPED:
        parser.add_argument("--" + key.replace("_", "-"), type=Path, help=f"bare disk base for {LABELS[key]}")
    args = parser.parse_args(argv)
    bases = {name: getattr(args, name) for name in TYPED if getattr(args, name)}
    if not bases or args.runs < 1:
        parser.error("provide at least one immutable disk base and a positive run count")
    for name, store in bases.items():
        if not (store / "MANIFEST").is_file() or (store / "CURRENT").exists():
            parser.error(f"expected an immutable build-disk base for {name}")
    bins = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    queries = {"uba100": (BENCH / "lubm/q14.rq").read_text(),
               "watdiv100": (BENCH / "watdiv/C3.rq").read_text(),
               "synthetic_lubm": dict(load_queries("synthetic:lubm"))[Q9]}
    os.environ["TRIPLELIGHT_HOST"] = "127.0.0.1"
    boot = Path("/proc/sys/kernel/random/boot_id")
    report = dict(timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  boot=boot.read_text().strip() if boot.exists() else None, kernel=platform.release(),
                  rayon_num_threads=os.environ.get("RAYON_NUM_THREADS"), order="ABBA",
                  platform=platform.system(), cache_mib=6144, stats=False, runs=args.runs,
                  cpu_scope="server lifetime including startup and both warm-ups, divided by runs + 2",
                  binary_sha256={tag: sha256(binary) for tag, binary in bins.items()}, queries={})
    for name, store in bases.items():
        query = queries[name]
        with server(bins["A"], store, False) as (url, _):
            _, body = drain(urlsplit(url).port, urlencode({"query": query}).encode())
        wires = expected_wires(body, TYPED[name])
        del body
        result = dict(query=LABELS[name], typed_answer=TYPED[name], manifest_sha256=sha256(store / "MANIFEST"),
                      query_sha256=hashlib.sha256(query.encode()).hexdigest(), formats={})
        report["queries"][name] = result
        for media, wire in wires.items():
            samples = dict(wire_sha256=wire, A=[], B=[])
            result["formats"][media] = samples
            for tag in report["order"]:
                _, sample = measure(bins[tag], store, name, query, args.runs, wire, validate=False, media=media)
                samples[tag].append(sample)
                print(name, media, tag, f"{sample['server_cpu_ms_per_request']:.3f} ms CPU/request",
                      f"{sample['median_ms']:.3f} ms median wall", sample["server_peak_kib"], "KiB", flush=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
